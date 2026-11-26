"""Make a bounded ChatGPT-plan request for source-bound composition candidates.

No login, model search, or paid fallback is implicit in this module.  The
request is written as evidence outside the project before the provider call,
and provider responses cannot directly replace the project work head.
"""
import time
import requests

from . import chatgpt_auth as auth
from .candidates import INSTRUCTIONS, encoded, parse_response


class ChatGPTProvider:
    def __init__(self, model='gpt-6.1-sol', proxy=None, folder=auth.DEFAULT_FOLDER):
        self.model, self.proxy, self.folder = model, proxy, folder

    def generate(self, request, cancelled=None):
        if cancelled and cancelled():
            raise ValueError('Generation cancelled')
        started = time.monotonic()
        transport = auth.Transport(self.proxy)
        try:
            with auth.vault(self.folder) as (data, save):
                record = auth.active_record(data, save, transport)
                with transport.request('POST', auth.RESOURCE + '/responses', stream=True,
                        timeout=(15, 300),
                        headers={'Authorization': 'Bearer ' + record['access_token']},
                        json={'model': self.model, 'store': False, 'stream': True,
                              'instructions': INSTRUCTIONS,
                              'input': [{'role': 'user', 'content': encoded(request).decode('utf-8')}]}) as stream:
                    result = auth.consume_stream(stream.iter_lines(), expected_text=None,
                                                 cancelled=cancelled, max_seconds=300)
            usage = result.get('usage') or {}
            safe_usage = {k: v for k, v in usage.items() if k in ('input_tokens', 'output_tokens', 'total_tokens')
                          and type(v) is int and v >= 0}
            call = {'provider': 'chatgpt_plan', 'model': result['model'] or self.model,
                    'requested_model': self.model, 'usage': safe_usage,
                    'elapsed_seconds': time.monotonic()-started, 'state': 'completed'}
            return result['text'], call
        except requests.RequestException:
            raise auth.AuthError('ChatGPT stream interrupted; no paid fallback') from None
        finally:
            transport.session.close()


def generate_project(path, intent, expected_revision, output, provider=None, cancelled=None, progress=None):
    """Persist evidence outside the project first; failed/stale calls never alter it."""
    from pathlib import Path
    from . import project_store as store
    from .candidates import build_request
    from .model import write_json
    from .candidate_store import save_batch
    progress = progress or (lambda message: None)
    with store._connection(path) as db:
        state, _, versions, _ = store._load(db)
        store._expect(state, expected_revision)
        piece = versions[state[1]]['piece']
    request = build_request(piece, expected_revision, intent)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output/'request.json', request)
    if provider is None or type(provider) is ChatGPTProvider:
        (output/'instructions.txt').write_text(INSTRUCTIONS, encoding='utf-8')
    write_json(output/'status.json', {'state': 'running', 'request_id': request['request_id']})
    try:
        progress('正在请求三个候选；当前工作版本保持不变。')
        text, call = (provider or ChatGPTProvider()).generate(request, cancelled=cancelled)
        (output/'response.txt').write_text(text, encoding='utf-8')
        write_json(output/'call.json', call)
        if cancelled and cancelled():
            raise ValueError('Generation cancelled')
        response = parse_response(text)
        progress('正在独立校验音符、范围、锁定、依赖组和 MIDI。')
        result = save_batch(path, request, response, call, expected_revision, cancelled=cancelled)
        # Descriptive review is not part of archive validation or musical ranking.
        # Never turn a successfully saved batch into a failed generation if this
        # optional observation cannot be produced.
        try:
            from .expression_evidence import compare_expression
            review = {'request_sha256': request['sha256'], 'source': request['source'],
                      'status': 'observations_only', 'candidates': []}
            for slot in result['slots']:
                if slot.get('version_id'):
                    review['candidates'].append({'strategy': slot['strategy'],
                        'version_id': slot['version_id'],
                        'observations': compare_expression(piece, store.read_version(path, slot['version_id']))})
            write_json(output/'expression-review.json', review)
        except Exception:
            progress('候选已保存；表达对照报告未生成，不能据此判断音乐质量。')
        write_json(output/'status.json', {'state': result['status'], **result})
        return result
    except BaseException as error:
        # Network wrappers redact credentials. Never serialize exception internals.
        write_json(output/'status.json', {'state': 'cancelled' if isinstance(error, KeyboardInterrupt)
                   or (cancelled and cancelled()) else 'failed', 'error': str(error)})
        raise

"""Make a bounded ChatGPT-plan request for source-bound composition candidates.

No login, model search, or paid fallback is implicit in this module.  The
request is written as evidence outside the project before the provider call,
and provider responses cannot directly replace the project work head.
"""
import time
import requests

from . import chatgpt_auth as auth
from .candidates import INSTRUCTIONS, encoded, parse_response


# Group the state and operations for chat gptprovider.
class ChatGPTProvider:
    # Set up the chat gptprovider state and dependencies.
    def __init__(self, model='gpt-6.1-sol', proxy=None, folder=auth.DEFAULT_FOLDER):
        # Assemble the tuple for model, proxy, folder.
        self.model, self.proxy, self.folder = model, proxy, folder

    # Generate.
    def generate(self, request, cancelled=None):
        # Reject this input when cancelled and cancelled().
        if cancelled and cancelled():
            raise ValueError('Generation cancelled')
        # Use monotonic on time to compute started.
        started = time.monotonic()
        # Prepare transport for this step.
        transport = auth.Transport(self.proxy)
        try:
            # Keep vault on auth scoped to this block.
            with auth.vault(self.folder) as (data, save):
                # Use active record on auth to compute record.
                record = auth.active_record(data, save, transport)
                # Keep request on transport scoped to this block.
                with transport.request('POST', auth.RESOURCE + '/responses', stream=True,
                        timeout=(15, 300),
                        headers={'Authorization': 'Bearer ' + record['access_token']},
                        json={'model': self.model, 'store': False, 'stream': True,
                              'instructions': INSTRUCTIONS,
                              'input': [{'role': 'user', 'content': encoded(request).decode('utf-8')}]}) as stream:
                    # Use consume stream on auth to compute result.
                    result = auth.consume_stream(stream.iter_lines(), expected_text=None,
                                                 cancelled=cancelled, max_seconds=300)
            usage = result.get('usage') or {}
            # Index the selected entries as safe usage.
            safe_usage = {k: v for k, v in usage.items() if k in ('input_tokens', 'output_tokens', 'total_tokens')
                          and type(v) is int and v >= 0}
            call = {'provider': 'chatgpt_plan', 'model': result['model'] or self.model,
                    'requested_model': self.model, 'usage': safe_usage,
                    'elapsed_seconds': time.monotonic()-started, 'state': 'completed'}
            return result['text'], call
        except requests.RequestException:
            raise auth.AuthError('ChatGPT stream interrupted; no paid fallback') from None
        finally:
            # Close on session.
            transport.session.close()


# Generate project.
def generate_project(path, intent, expected_revision, output, provider=None, cancelled=None, progress=None):
    """Persist evidence outside the project first; failed/stale calls never alter it."""
    from pathlib import Path
    from . import project_store as store
    from .candidates import build_request
    from .model import write_json
    from .candidate_store import save_batch
    progress = progress or (lambda message: None)
    # Keep connection on store scoped to this block.
    with store._connection(path) as db:
        # Use load on store to compute state, , versions, .
        state, _, versions, _ = store._load(db)
        # Expect on store.
        store._expect(state, expected_revision)
        piece = versions[state[1]]['piece']
    # Use build request to compute request.
    request = build_request(piece, expected_revision, intent)
    # Use path to compute output.
    output = Path(output)
    # Mkdir on output.
    output.mkdir(parents=True, exist_ok=False)
    # Write json.
    write_json(output/'request.json', request)
    # Handle the case where provider is None or type(provider) is ChatGPTProvider.
    if provider is None or type(provider) is ChatGPTProvider:
        # Write text.
        (output/'instructions.txt').write_text(INSTRUCTIONS, encoding='utf-8')
    # Write json.
    write_json(output/'status.json', {'state': 'running', 'request_id': request['request_id']})
    try:
        # Progress.
        progress('正在请求三个候选；当前工作版本保持不变。')
        # Use generate to compute text, call.
        text, call = (provider or ChatGPTProvider()).generate(request, cancelled=cancelled)
        # Write text.
        (output/'response.txt').write_text(text, encoding='utf-8')
        # Write json.
        write_json(output/'call.json', call)
        # Reject this input when cancelled and cancelled().
        if cancelled and cancelled():
            raise ValueError('Generation cancelled')
        # Use parse response to compute response.
        response = parse_response(text)
        # Progress.
        progress('正在独立校验音符、范围、锁定、依赖组和 MIDI。')
        # Use save batch to compute result.
        result = save_batch(path, request, response, call, expected_revision, cancelled=cancelled)
        # Descriptive review is not part of archive validation or musical ranking.
        # Never turn a successfully saved batch into a failed generation if this
        # optional observation cannot be produced.
        try:
            from .expression_evidence import compare_expression
            review = {'request_sha256': request['sha256'], 'source': request['source'],
                      'status': 'observations_only', 'candidates': []}
            # Process slot from result['slots'].
            for slot in result['slots']:
                # Handle the case where slot.get('version_id').
                if slot.get('version_id'):
                    # Collect this entry in review['candidates'].
                    review['candidates'].append({'strategy': slot['strategy'],
                        'version_id': slot['version_id'],
                        'observations': compare_expression(piece, store.read_version(path, slot['version_id']))})
            # Write json.
            write_json(output/'expression-review.json', review)
        except Exception:
            # Progress.
            progress('候选已保存；表达对照报告未生成，不能据此判断音乐质量。')
        # Write json.
        write_json(output/'status.json', {'state': result['status'], **result})
        return result
    except BaseException as error:
        # Network wrappers redact credentials. Never serialize exception internals.
        write_json(output/'status.json', {'state': 'cancelled' if isinstance(error, KeyboardInterrupt)
                   or (cancelled and cancelled()) else 'failed', 'error': str(error)})
        raise

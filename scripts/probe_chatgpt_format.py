"""Bounded diagnostic of a fixed non-musical probe; never logs credentials."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from piano_assistant import chatgpt_auth as auth


def main():
    transport = auth.Transport(sys.argv[1] if len(sys.argv) > 1 else None)
    with auth.vault() as (data, save):
        record = auth.active_record(data, save, transport)
        with transport.request('POST', auth.RESOURCE + '/responses', stream=True,
                headers={'Authorization': 'Bearer ' + record['access_token']},
                json={'model': 'gpt-6.1-sol', 'store': False, 'stream': True,
                      'input': [{'role': 'user', 'content': 'Reply with exactly: PIANO_CONNECTION_OK'}]}) as response:
            started, total = time.monotonic(), 0
            for raw in response.iter_lines():
                total += len(raw)
                if total > 2_000_000 or time.monotonic() - started > 120:
                    raise auth.AuthError('Diagnostic limit exceeded')
                if not raw.startswith(b'data:'):
                    continue
                payload = raw[5:].strip()
                if payload == b'[DONE]':
                    break
                event = json.loads(payload)
                kind = event.get('type', '')
                summary = {'type': kind}
                if kind == 'response.output_text.delta':
                    summary['delta'] = str(event.get('delta', ''))[:200]
                if kind.startswith('response.') and isinstance(event.get('response'), dict):
                    result = event['response']
                    summary.update(status=result.get('status'), model=result.get('model'))
                    if kind == 'response.completed':
                        summary.update(usage=result.get('usage'), output=[
                            {'type': item.get('type'), 'content': [
                                {'type': c.get('type'), 'text': str(c.get('text', ''))[:200]}
                                for c in item.get('content', []) if isinstance(c, dict)]}
                            for item in result.get('output', []) if isinstance(item, dict)])
                print(json.dumps(summary, ensure_ascii=True), flush=True)


if __name__ == '__main__':
    main()

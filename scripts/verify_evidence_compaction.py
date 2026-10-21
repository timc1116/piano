"""Local-only comparison of saved R1 requests; no provider or archive writes."""
import json
import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from piano_assistant.composition_context import compact_evidence, expand_evidence
from piano_assistant.candidates import build_request, encoded, evaluate_response, validate_request
from piano_assistant.model import sha256, write_json
from piano_assistant.candidate_store import list_batches


def compact_bytes(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))


def verify(root, output):
    results = []
    for case in json.loads((root/'work/arrangement-root-cause/request-audit.json').read_text('utf-8')):
        folder = root/case['folder']
        original_path = folder/'Original/piece.json'
        if not original_path.exists():
            original_path = folder.parent/'Original/piece.json'
        paths = [folder/'request.json', folder/'response.txt', original_path]
        hashes = {str(p): sha256(p) for p in paths}
        old = json.loads(paths[0].read_text('utf-8'))
        piece = json.loads(original_path.read_text('utf-8'))
        response = json.loads(paths[1].read_text('utf-8'))
        validate_request(piece, old)
        new = build_request(piece, old['revision'], old['intent'], old['request_id'])
        expected = compact_evidence(old['evidence']['composition'])
        assert new['evidence']['composition'] == expected
        restored = expand_evidence(expected)
        assert restored == old['evidence']['composition']
        assert new['context'] == old['context']
        rebound = deepcopy(response)
        rebound['request_sha256'] = new['sha256']
        # Identical archived operations under both requests, not a new model response.
        old_result, old_pieces = evaluate_response(piece, old, response)
        new_result, new_pieces = evaluate_response(piece, new, rebound)
        # New request fingerprints necessarily produce new candidate version IDs.
        bindings = {new['sha256']: old['sha256']}
        for a, b in zip(old_result['slots'], new_result['slots']):
            if 'version_id' in a:
                bindings[b['version_id']] = a['version_id']

        def normalize(value):
            if isinstance(value, dict):
                return {bindings.get(k, k): normalize(v) for k, v in value.items()}
            if isinstance(value, list):
                return [normalize(v) for v in value]
            return bindings.get(value, value) if isinstance(value, str) else value

        assert old_pieces == normalize(new_pieces)
        assert old_result == normalize(new_result)
        archive = folder.parent/'candidates.piano'
        replay = None
        if archive.exists():
            archive_hash = sha256(archive)
            replay = len(list_batches(archive))
            assert sha256(archive) == archive_hash
        assert all(sha256(p) == h for p, h in hashes.items())
        harmony = restored['harmony']
        result = dict(folder=case['folder'], source_hashes=hashes,
            request_compact_bytes_before=compact_bytes(old), request_compact_bytes_after=compact_bytes(new),
            provider_json_bytes_before=len(encoded(old)), provider_json_bytes_after=len(encoded(new)),
            composition_bytes_before=compact_bytes(restored), composition_bytes_after=compact_bytes(expected),
            exact_evidence_roundtrip=True, exact_context=True,
            candidate_results_equal_except_request_and_version_bindings=True,
            archive_batches_replayed=replay, original_files_unchanged=True,
            chord_occurrences=sum(len(v['candidates']) for h in harmony for w in h['windows']['items'] for v in w['views']),
            unique_chord_entries=len(expected['reference_tables']['chord_candidates']),
            retained_fields=list(restored),
            harmony_sampling=[dict(id=h['id'], **{k:v for k,v in h['windows'].items() if k!='items'}) for h in harmony])
        results.append(result)
    output.mkdir(parents=True, exist_ok=True)
    write_json(output/'comparison.json', results)
    print(json.dumps(results, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    verify(root, root/'work/arrangement-R2')

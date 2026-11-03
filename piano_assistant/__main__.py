import argparse
import json
import sys


def main():
    parser = argparse.ArgumentParser(description="Local piano evidence and composition workflow")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser('project-generate', help='Generate three real ChatGPT-plan MIDI candidates without adopting them')
    generate.add_argument('project')
    generate.add_argument('--intent', required=True)
    generate.add_argument('--expected-revision', type=int, required=True)
    generate.add_argument('--out', required=True, help='New local evidence directory')
    generate.add_argument('--model', default='gpt-6.1-sol')
    generate.add_argument('--proxy')
    candidate_request = commands.add_parser('project-candidate-request', help='Prepare a source-bound offline request')
    candidate_request.add_argument('project')
    candidate_request.add_argument('--intent', required=True)
    candidate_request.add_argument('--expected-revision', type=int, required=True)
    candidate_request.add_argument('--out', required=True)
    offline = commands.add_parser('project-candidate-import', help='Validate a manual/offline response; never claims a real provider call')
    offline.add_argument('project')
    offline.add_argument('request')
    offline.add_argument('response')
    offline.add_argument('--expected-revision', type=int, required=True)
    batches = commands.add_parser('project-candidates', help='Read saved candidate requests, results and changes offline')
    batches.add_argument('project')
    analyze = commands.add_parser("analyze", help="Analyze audio, MIDI or a saved piece.json")
    analyze.add_argument("input")
    analyze.add_argument("--out", required=True, help="New output directory; existing directories are never overwritten")
    analyze.add_argument("--backend", default=None, help="Audio transcription backend (default: basic-pitch)")
    commands.add_parser("backends", help="List registered capabilities without loading models")
    chatgpt = commands.add_parser('chatgpt', help='Official ChatGPT plan login and connection test')
    chatgpt.add_argument('action', choices=['login', 'status', 'models', 'probe', 'logout'])
    chatgpt.add_argument('--proxy', help='Explicit HTTP CONNECT proxy; does not change system settings')
    chatgpt.add_argument('--account', help='Saved account ID for reauthorization')
    chatgpt.add_argument('--model', help='Account model ID for the small connection test')
    voices = commands.add_parser("estimate-voices", help="Review unconfirmed continuity strands from a saved piece")
    voices.add_argument("piece")
    voices.add_argument("--out", required=True)
    estimate = commands.add_parser("estimate-grid", help="Estimate unconfirmed beat/tempo candidates from audio")
    estimate.add_argument("input")
    estimate.add_argument("--out", required=True)
    grid = commands.add_parser("confirm-grid", help="Save an explicitly user-confirmed time grid without changing notes")
    grid.add_argument("piece")
    grid.add_argument("config")
    grid.add_argument("--out", required=True)
    notation = commands.add_parser(
        "confirm-notation-voices",
        help="Save a complete explicitly confirmed note-to-musical-voice assignment")
    notation.add_argument("piece")
    notation.add_argument("config")
    notation.add_argument("--out", required=True)
    fingering_candidates = commands.add_parser(
        "fingering-candidates", help="Enumerate bounded candidate-only fingerings")
    fingering_candidates.add_argument("piece")
    fingering_candidates.add_argument("--out", required=True)
    fingering_candidates.add_argument("--limit", type=int, default=8)
    fingering = commands.add_parser(
        "confirm-fingerings", help="Save a complete explicit user fingering confirmation")
    fingering.add_argument("piece")
    fingering.add_argument("config")
    fingering.add_argument("--out", required=True)
    annotation = commands.add_parser("annotate", help="Save explicit note labels and persistent locks")
    annotation.add_argument("piece")
    annotation.add_argument("plan")
    annotation.add_argument("--out", required=True)
    constraints = commands.add_parser("constrain", help="Save source-bound preservation and seconds-range constraints")
    constraints.add_argument("piece")
    constraints.add_argument("plan")
    constraints.add_argument("--out", required=True)
    protection = commands.add_parser("protect", help="Save source-bound editing range and fragment/note locks")
    protection.add_argument("piece")
    protection.add_argument("plan")
    protection.add_argument("--out", required=True)
    revise = commands.add_parser("revise", help="Apply explicit note edits without retranscribing")
    revise.add_argument("piece")
    revise.add_argument("plan")
    revise.add_argument("--out", required=True)
    correct = commands.add_parser("correct", help="Apply source-bound transcription corrections to a new version")
    correct.add_argument("piece")
    correct.add_argument("plan")
    correct.add_argument("--out", required=True)
    compare = commands.add_parser("compare", help="Compare two saved versions")
    compare.add_argument("original")
    compare.add_argument("revised")
    project_init = commands.add_parser("project-init", help="Archive original audio and initial transcription in a new local project")
    for field in ("recording", "input-audio", "piece", "midi", "binding", "out"):
        project_init.add_argument("--" + field, required=True)
    project_open = commands.add_parser("project-open", help="Verify and reopen a saved local project")
    project_open.add_argument("project")
    review_window = commands.add_parser('review-ui', help='Open the local Windows piano listening/correction window')
    review_window.add_argument('project', nargs='?')
    diagnostics = commands.add_parser(
        'desktop-diagnostics', help='Run offline installation checks without loading models or using the network')
    diagnostics.add_argument('--out', help='Write a bilingual UTF-8 text report atomically')
    project_review = commands.add_parser('project-review', help='Save an explicit source-bound listening declaration')
    project_review.add_argument('project')
    project_review.add_argument('plan')
    project_review.add_argument('--expected-revision', type=int, required=True)
    project_correct = commands.add_parser("project-correct", help="Save a source-bound correction and atomically update the project head")
    project_correct.add_argument("project")
    project_correct.add_argument("plan")
    project_correct.add_argument("--expected-revision", type=int, required=True)
    project_protect = commands.add_parser("project-protect", help="Save explicit protection settings in a project")
    project_protect.add_argument("project")
    project_protect.add_argument("plan")
    project_protect.add_argument("--expected-revision", type=int, required=True)
    project_restore = commands.add_parser("project-restore", help="Restore an existing version without deleting history")
    project_restore.add_argument("project")
    project_restore.add_argument("version")
    project_restore.add_argument("--expected-revision", type=int, required=True)
    project_export = commands.add_parser("project-export", help="Export a saved version to a new directory")
    project_export.add_argument("project")
    project_export.add_argument("--version")
    project_export.add_argument("--out", required=True)
    project_musicxml = commands.add_parser(
        "project-musicxml", help="Export a notation-safe saved version as MusicXML")
    project_musicxml.add_argument("project")
    project_musicxml.add_argument("--version")
    project_musicxml.add_argument("--out", required=True)
    project_notation = commands.add_parser(
        "project-confirm-notation-voices",
        help="Save explicit notation voices as a new project version")
    project_notation.add_argument("project")
    project_notation.add_argument("config")
    project_notation.add_argument("--expected-revision", type=int, required=True)
    project_fingering = commands.add_parser(
        "project-confirm-fingerings", help="Save explicit fingerings as a new project version")
    project_fingering.add_argument("project")
    project_fingering.add_argument("config")
    project_fingering.add_argument("--expected-revision", type=int, required=True)
    asset_export = commands.add_parser("project-asset", help="Export an exact archived source asset to a new file")
    asset_export.add_argument("project")
    asset_export.add_argument("name", choices=["recording", "transcription_input", "initial_piece", "initial_midi"])
    asset_export.add_argument("--out", required=True)
    args = parser.parse_args()
    try:
        if args.command == 'chatgpt':
            from . import chatgpt_auth as auth
            transport = auth.Transport(args.proxy)
            if args.action == 'login':
                result = auth.login(transport, account=args.account)
            elif args.action == 'status':
                result = auth.status()
            elif args.action == 'logout':
                result = auth.logout(transport)
            else:
                if args.action == 'probe' and not args.model:
                    raise ValueError('Specify --model from the account model list')
                with auth.vault() as (data, save):
                    record = auth.active_record(data, save, transport)
                    result = auth.models(transport, record) if args.action == 'models' else auth.probe(transport, record, args.model)
        elif args.command.startswith("project-"):
            from . import project_store
            from .model import read_json
            if args.command == "project-init":
                result = project_store.create_project(args.out, args.recording, args.input_audio,
                                                      args.piece, args.midi, read_json(args.binding))
            elif args.command == 'project-generate':
                from .candidate_provider import generate_project, ChatGPTProvider
                result = generate_project(args.project, args.intent, args.expected_revision, args.out,
                    ChatGPTProvider(args.model, args.proxy), progress=lambda message: print(message, file=sys.stderr))
            elif args.command == 'project-candidate-request':
                from .candidate_store import prepare_request
                from .candidates import encoded
                result = prepare_request(args.project, args.intent, args.expected_revision)
                with open(args.out, 'xb') as stream:
                    stream.write(encoded(result))
                result = {'request_id': result['request_id'], 'output': args.out, 'state': 'prepared_offline'}
            elif args.command == 'project-candidate-import':
                from pathlib import Path
                from .candidate_store import save_batch
                from .candidates import parse_response
                result = save_batch(args.project, read_json(args.request),
                    parse_response(Path(args.response).read_text(encoding='utf-8-sig')),
                    dict(provider='manual_offline', model='manual', requested_model='manual',
                         usage={}, elapsed_seconds=0, state='completed'), args.expected_revision)
            elif args.command == 'project-candidates':
                from .candidate_store import list_batches
                result = list_batches(args.project)
            elif args.command == "project-open":
                result = project_store.inspect_project(args.project)
            elif args.command == 'project-review':
                result = project_store.review_project(args.project, read_json(args.plan), args.expected_revision)
            elif args.command == "project-correct":
                result = project_store.correct_project(args.project, read_json(args.plan), args.expected_revision)
            elif args.command == "project-protect":
                result = project_store.protect_project(args.project, read_json(args.plan), args.expected_revision)
            elif args.command == "project-restore":
                result = project_store.restore_project(args.project, args.version, args.expected_revision)
            elif args.command == "project-asset":
                result = project_store.export_asset(args.project, args.name, args.out)
            elif args.command == "project-musicxml":
                result = project_store.export_musicxml_version(
                    args.project, args.out, args.version)
            elif args.command == "project-confirm-notation-voices":
                result = project_store.confirm_notation_voices_project(
                    args.project, read_json(args.config), args.expected_revision)
            elif args.command == "project-confirm-fingerings":
                result = project_store.confirm_fingerings_project(
                    args.project, read_json(args.config), args.expected_revision)
            else:
                result = project_store.export_version(args.project, args.out, args.version)
        elif args.command == 'review-ui':
            from .review_ui import launch
            launch(args.project)
            result = {'state': 'closed'}
        elif args.command == 'desktop-diagnostics':
            from .desktop_diagnostics import diagnose, write_report
            result = diagnose()
            if args.out:
                result['report'] = write_report(result, args.out)
            if result['state'] != 'ready':
                print(json.dumps(result, ensure_ascii=True))
                return 2
        elif args.command == "analyze":
            from .pipeline import run_analysis
            result = run_analysis(args.input, args.out, backend=args.backend)
        elif args.command == "backends":
            from .backends import list_backends
            result = {"contract_version": "1", "backends": list_backends()}
        elif args.command == "estimate-grid":
            from .beat_candidates import estimate_grid_file
            result = estimate_grid_file(args.input, args.out)
        elif args.command == "estimate-voices":
            from .voice_candidates import estimate_voices_file
            result = estimate_voices_file(args.piece, args.out)
        elif args.command == "confirm-grid":
            from .time_grid import confirm_grid_file
            result = confirm_grid_file(args.piece, args.config, args.out)
        elif args.command == "confirm-notation-voices":
            from .notation_voices import confirm_notation_voices_file
            result = confirm_notation_voices_file(args.piece, args.config, args.out)
        elif args.command == "fingering-candidates":
            from .fingering import candidates_file
            result = candidates_file(args.piece, args.out, args.limit)
        elif args.command == "confirm-fingerings":
            from .fingering import confirm_file
            result = confirm_file(args.piece, args.config, args.out)
        elif args.command == "annotate":
            from .annotations import annotate_file
            result = annotate_file(args.piece, args.plan, args.out)
        elif args.command == "revise":
            from .revision import revise_file
            result = revise_file(args.piece, args.plan, args.out)
        elif args.command == "correct":
            from .correction import correct_file
            result = correct_file(args.piece, args.plan, args.out)
        elif args.command == "constrain":
            from .constraints import constrain_file
            result = constrain_file(args.piece, args.plan, args.out)
        elif args.command == "protect":
            from .protection import protect_file
            result = protect_file(args.piece, args.plan, args.out)
        else:
            from .model import read_json
            from .revision import compare as compare_versions
            result = compare_versions(read_json(args.original), read_json(args.revised))
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    # Machine-readable output must survive Windows redirected console encodings.
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

import argparse
import json
import sys


def main():
    # Use argument parser on argparse to compute parser.
    parser = argparse.ArgumentParser(description="Local piano evidence and composition workflow")
    # Use add subparsers on parser to compute commands.
    commands = parser.add_subparsers(dest="command", required=True)
    # Use add parser on commands to compute generate.
    generate = commands.add_parser('project-generate', help='Generate three real ChatGPT-plan MIDI candidates without adopting them')
    # Add argument on generate.
    generate.add_argument('project')
    # Add argument on generate.
    generate.add_argument('--intent', required=True)
    # Add argument on generate.
    generate.add_argument('--expected-revision', type=int, required=True)
    # Add argument on generate.
    generate.add_argument('--out', required=True, help='New local evidence directory')
    # Add argument on generate.
    generate.add_argument('--model', default='gpt-6.1-sol')
    # Add argument on generate.
    generate.add_argument('--proxy')
    # Use add parser on commands to compute candidate request.
    candidate_request = commands.add_parser('project-candidate-request', help='Prepare a source-bound offline request')
    # Add argument on candidate request.
    candidate_request.add_argument('project')
    # Add argument on candidate request.
    candidate_request.add_argument('--intent', required=True)
    # Add argument on candidate request.
    candidate_request.add_argument('--expected-revision', type=int, required=True)
    # Add argument on candidate request.
    candidate_request.add_argument('--out', required=True)
    # Use add parser on commands to compute offline.
    offline = commands.add_parser('project-candidate-import', help='Validate a manual/offline response; never claims a real provider call')
    # Add argument on offline.
    offline.add_argument('project')
    # Add argument on offline.
    offline.add_argument('request')
    # Add argument on offline.
    offline.add_argument('response')
    # Add argument on offline.
    offline.add_argument('--expected-revision', type=int, required=True)
    # Use add parser on commands to compute batches.
    batches = commands.add_parser('project-candidates', help='Read saved candidate requests, results and changes offline')
    # Add argument on batches.
    batches.add_argument('project')
    # Use add parser on commands to compute analyze.
    analyze = commands.add_parser("analyze", help="Analyze audio, MIDI or a saved piece.json")
    # Add argument on analyze.
    analyze.add_argument("input")
    # Add argument on analyze.
    analyze.add_argument("--out", required=True, help="New output directory; existing directories are never overwritten")
    # Add argument on analyze.
    analyze.add_argument("--backend", default=None, help="Audio transcription backend (default: basic-pitch)")
    # Add parser on commands.
    commands.add_parser("backends", help="List registered capabilities without loading models")
    # Use add parser on commands to compute chatgpt.
    chatgpt = commands.add_parser('chatgpt', help='Official ChatGPT plan login and connection test')
    # Add argument on chatgpt.
    chatgpt.add_argument('action', choices=['login', 'status', 'models', 'probe', 'logout'])
    # Add argument on chatgpt.
    chatgpt.add_argument('--proxy', help='Explicit HTTP CONNECT proxy; does not change system settings')
    # Add argument on chatgpt.
    chatgpt.add_argument('--account', help='Saved account ID for reauthorization')
    # Add argument on chatgpt.
    chatgpt.add_argument('--model', help='Account model ID for the small connection test')
    # Use add parser on commands to compute voices.
    voices = commands.add_parser("estimate-voices", help="Review unconfirmed continuity strands from a saved piece")
    # Add argument on voices.
    voices.add_argument("piece")
    # Add argument on voices.
    voices.add_argument("--out", required=True)
    # Use add parser on commands to compute estimate.
    estimate = commands.add_parser("estimate-grid", help="Estimate unconfirmed beat/tempo candidates from audio")
    # Add argument on estimate.
    estimate.add_argument("input")
    # Add argument on estimate.
    estimate.add_argument("--out", required=True)
    # Use add parser on commands to compute grid.
    grid = commands.add_parser("confirm-grid", help="Save an explicitly user-confirmed time grid without changing notes")
    # Add argument on grid.
    grid.add_argument("piece")
    # Add argument on grid.
    grid.add_argument("config")
    # Add argument on grid.
    grid.add_argument("--out", required=True)
    # Use add parser on commands to compute notation.
    notation = commands.add_parser(
        "confirm-notation-voices",
        help="Save a complete explicitly confirmed note-to-musical-voice assignment")
    # Add argument on notation.
    notation.add_argument("piece")
    # Add argument on notation.
    notation.add_argument("config")
    # Add argument on notation.
    notation.add_argument("--out", required=True)
    # Use add parser on commands to compute fingering candidates.
    fingering_candidates = commands.add_parser(
        "fingering-candidates", help="Enumerate bounded candidate-only fingerings")
    # Add argument on fingering candidates.
    fingering_candidates.add_argument("piece")
    # Add argument on fingering candidates.
    fingering_candidates.add_argument("--out", required=True)
    # Add argument on fingering candidates.
    fingering_candidates.add_argument("--limit", type=int, default=8)
    # Use add parser on commands to compute fingering.
    fingering = commands.add_parser(
        "confirm-fingerings", help="Save a complete explicit user fingering confirmation")
    # Add argument on fingering.
    fingering.add_argument("piece")
    # Add argument on fingering.
    fingering.add_argument("config")
    # Add argument on fingering.
    fingering.add_argument("--out", required=True)
    # Use add parser on commands to compute annotation.
    annotation = commands.add_parser("annotate", help="Save explicit note labels and persistent locks")
    # Add argument on annotation.
    annotation.add_argument("piece")
    # Add argument on annotation.
    annotation.add_argument("plan")
    # Add argument on annotation.
    annotation.add_argument("--out", required=True)
    # Use add parser on commands to compute constraints.
    constraints = commands.add_parser("constrain", help="Save source-bound preservation and seconds-range constraints")
    # Add argument on constraints.
    constraints.add_argument("piece")
    # Add argument on constraints.
    constraints.add_argument("plan")
    # Add argument on constraints.
    constraints.add_argument("--out", required=True)
    # Use add parser on commands to compute protection.
    protection = commands.add_parser("protect", help="Save source-bound editing range and fragment/note locks")
    # Add argument on protection.
    protection.add_argument("piece")
    # Add argument on protection.
    protection.add_argument("plan")
    # Add argument on protection.
    protection.add_argument("--out", required=True)
    # Use add parser on commands to compute revise.
    revise = commands.add_parser("revise", help="Apply explicit note edits without retranscribing")
    # Add argument on revise.
    revise.add_argument("piece")
    # Add argument on revise.
    revise.add_argument("plan")
    # Add argument on revise.
    revise.add_argument("--out", required=True)
    # Use add parser on commands to compute correct.
    correct = commands.add_parser("correct", help="Apply source-bound transcription corrections to a new version")
    # Add argument on correct.
    correct.add_argument("piece")
    # Add argument on correct.
    correct.add_argument("plan")
    # Add argument on correct.
    correct.add_argument("--out", required=True)
    # Use add parser on commands to compute compare.
    compare = commands.add_parser("compare", help="Compare two saved versions")
    # Add argument on compare.
    compare.add_argument("original")
    # Add argument on compare.
    compare.add_argument("revised")
    # Use add parser on commands to compute project init.
    project_init = commands.add_parser("project-init", help="Archive original audio and initial transcription in a new local project")
    # Process each field.
    for field in ("recording", "input-audio", "piece", "midi", "binding", "out"):
        # Add argument on project init.
        project_init.add_argument("--" + field, required=True)
    # Use add parser on commands to compute project open.
    project_open = commands.add_parser("project-open", help="Verify and reopen a saved local project")
    # Add argument on project open.
    project_open.add_argument("project")
    # Use add parser on commands to compute review window.
    review_window = commands.add_parser('review-ui', help='Open the local Windows piano listening/correction window')
    # Add argument on review window.
    review_window.add_argument('project', nargs='?')
    # Use add parser on commands to compute diagnostics.
    diagnostics = commands.add_parser(
        'desktop-diagnostics', help='Run offline installation checks without loading models or using the network')
    # Add argument on diagnostics.
    diagnostics.add_argument('--out', help='Write a bilingual UTF-8 text report atomically')
    # Use add parser on commands to compute project review.
    project_review = commands.add_parser('project-review', help='Save an explicit source-bound listening declaration')
    # Add argument on project review.
    project_review.add_argument('project')
    # Add argument on project review.
    project_review.add_argument('plan')
    # Add argument on project review.
    project_review.add_argument('--expected-revision', type=int, required=True)
    # Use add parser on commands to compute project correct.
    project_correct = commands.add_parser("project-correct", help="Save a source-bound correction and atomically update the project head")
    # Add argument on project correct.
    project_correct.add_argument("project")
    # Add argument on project correct.
    project_correct.add_argument("plan")
    # Add argument on project correct.
    project_correct.add_argument("--expected-revision", type=int, required=True)
    # Use add parser on commands to compute project protect.
    project_protect = commands.add_parser("project-protect", help="Save explicit protection settings in a project")
    # Add argument on project protect.
    project_protect.add_argument("project")
    # Add argument on project protect.
    project_protect.add_argument("plan")
    # Add argument on project protect.
    project_protect.add_argument("--expected-revision", type=int, required=True)
    # Use add parser on commands to compute project restore.
    project_restore = commands.add_parser("project-restore", help="Restore an existing version without deleting history")
    # Add argument on project restore.
    project_restore.add_argument("project")
    # Add argument on project restore.
    project_restore.add_argument("version")
    # Add argument on project restore.
    project_restore.add_argument("--expected-revision", type=int, required=True)
    # Use add parser on commands to compute project export.
    project_export = commands.add_parser("project-export", help="Export a saved version to a new directory")
    # Add argument on project export.
    project_export.add_argument("project")
    # Add argument on project export.
    project_export.add_argument("--version")
    # Add argument on project export.
    project_export.add_argument("--out", required=True)
    # Use add parser on commands to compute project musicxml.
    project_musicxml = commands.add_parser(
        "project-musicxml", help="Export a notation-safe saved version as MusicXML")
    # Add argument on project musicxml.
    project_musicxml.add_argument("project")
    # Add argument on project musicxml.
    project_musicxml.add_argument("--version")
    # Add argument on project musicxml.
    project_musicxml.add_argument("--out", required=True)
    # Use add parser on commands to compute project notation.
    project_notation = commands.add_parser(
        "project-confirm-notation-voices",
        help="Save explicit notation voices as a new project version")
    # Add argument on project notation.
    project_notation.add_argument("project")
    # Add argument on project notation.
    project_notation.add_argument("config")
    # Add argument on project notation.
    project_notation.add_argument("--expected-revision", type=int, required=True)
    # Use add parser on commands to compute project fingering.
    project_fingering = commands.add_parser(
        "project-confirm-fingerings", help="Save explicit fingerings as a new project version")
    # Add argument on project fingering.
    project_fingering.add_argument("project")
    # Add argument on project fingering.
    project_fingering.add_argument("config")
    # Add argument on project fingering.
    project_fingering.add_argument("--expected-revision", type=int, required=True)
    # Use add parser on commands to compute asset export.
    asset_export = commands.add_parser("project-asset", help="Export an exact archived source asset to a new file")
    # Add argument on asset export.
    asset_export.add_argument("project")
    # Add argument on asset export.
    asset_export.add_argument("name", choices=["recording", "transcription_input", "initial_piece", "initial_midi"])
    # Add argument on asset export.
    asset_export.add_argument("--out", required=True)
    # Use parse args on parser to compute args.
    args = parser.parse_args()
    try:
        # Handle the case where args.command == 'chatgpt'.
        if args.command == 'chatgpt':
            from . import chatgpt_auth as auth
            # Prepare transport for this step.
            transport = auth.Transport(args.proxy)
            # Handle the case where args.action == 'login'.
            if args.action == 'login':
                # Use login on auth to compute result.
                result = auth.login(transport, account=args.account)
            elif args.action == 'status':
                # Use status on auth to compute result.
                result = auth.status()
            elif args.action == 'logout':
                # Use logout on auth to compute result.
                result = auth.logout(transport)
            else:
                # Reject this input when args.action == 'probe' and (not args.model).
                if args.action == 'probe' and not args.model:
                    raise ValueError('Specify --model from the account model list')
                # Keep vault on auth scoped to this block.
                with auth.vault() as (data, save):
                    # Use active record on auth to compute record.
                    record = auth.active_record(data, save, transport)
                    # Choose result based on args.action == 'models'.
                    result = auth.models(transport, record) if args.action == 'models' else auth.probe(transport, record, args.model)
        elif args.command.startswith("project-"):
            from . import project_store
            from .model import read_json
            # Handle the case where args.command == 'project-init'.
            if args.command == "project-init":
                # Use create project on project store to compute result.
                result = project_store.create_project(args.out, args.recording, args.input_audio,
                                                      args.piece, args.midi, read_json(args.binding))
            elif args.command == 'project-generate':
                from .candidate_provider import generate_project, ChatGPTProvider
                # Use generate project to compute result.
                result = generate_project(args.project, args.intent, args.expected_revision, args.out,
                    ChatGPTProvider(args.model, args.proxy), progress=lambda message: print(message, file=sys.stderr))
            elif args.command == 'project-candidate-request':
                from .candidate_store import prepare_request
                from .candidates import encoded
                # Use prepare request to compute result.
                result = prepare_request(args.project, args.intent, args.expected_revision)
                # Open args.out only for this block.
                with open(args.out, 'xb') as stream:
                    # Write on stream.
                    stream.write(encoded(result))
                result = {'request_id': result['request_id'], 'output': args.out, 'state': 'prepared_offline'}
            elif args.command == 'project-candidate-import':
                from pathlib import Path
                from .candidate_store import save_batch
                from .candidates import parse_response
                # Use save batch to compute result.
                result = save_batch(args.project, read_json(args.request),
                    parse_response(Path(args.response).read_text(encoding='utf-8-sig')),
                    dict(provider='manual_offline', model='manual', requested_model='manual',
                         usage={}, elapsed_seconds=0, state='completed'), args.expected_revision)
            elif args.command == 'project-candidates':
                from .candidate_store import list_batches
                # Use list batches to compute result.
                result = list_batches(args.project)
            elif args.command == "project-open":
                # Use inspect project on project store to compute result.
                result = project_store.inspect_project(args.project)
            elif args.command == 'project-review':
                # Use review project on project store to compute result.
                result = project_store.review_project(args.project, read_json(args.plan), args.expected_revision)
            elif args.command == "project-correct":
                # Use correct project on project store to compute result.
                result = project_store.correct_project(args.project, read_json(args.plan), args.expected_revision)
            elif args.command == "project-protect":
                # Use protect project on project store to compute result.
                result = project_store.protect_project(args.project, read_json(args.plan), args.expected_revision)
            elif args.command == "project-restore":
                # Use restore project on project store to compute result.
                result = project_store.restore_project(args.project, args.version, args.expected_revision)
            elif args.command == "project-asset":
                # Use export asset on project store to compute result.
                result = project_store.export_asset(args.project, args.name, args.out)
            elif args.command == "project-musicxml":
                # Use export musicxml version on project store to compute result.
                result = project_store.export_musicxml_version(
                    args.project, args.out, args.version)
            elif args.command == "project-confirm-notation-voices":
                # Use confirm notation voices project on project store to compute result.
                result = project_store.confirm_notation_voices_project(
                    args.project, read_json(args.config), args.expected_revision)
            elif args.command == "project-confirm-fingerings":
                # Use confirm fingerings project on project store to compute result.
                result = project_store.confirm_fingerings_project(
                    args.project, read_json(args.config), args.expected_revision)
            else:
                # Use export version on project store to compute result.
                result = project_store.export_version(args.project, args.out, args.version)
        elif args.command == 'review-ui':
            from .review_ui import launch
            # Launch.
            launch(args.project)
            result = {'state': 'closed'}
        elif args.command == 'desktop-diagnostics':
            from .desktop_diagnostics import diagnose, write_report
            # Use diagnose to compute result.
            result = diagnose()
            # Handle the case where args.out.
            if args.out:
                # Use write report to compute result['report'].
                result['report'] = write_report(result, args.out)
            # Handle the case where result['state'] != 'ready'.
            if result['state'] != 'ready':
                print(json.dumps(result, ensure_ascii=True))
                return 2
        elif args.command == "analyze":
            from .pipeline import run_analysis
            # Use run analysis to compute result.
            result = run_analysis(args.input, args.out, backend=args.backend)
        elif args.command == "backends":
            from .backends import list_backends
            result = {"contract_version": "1", "backends": list_backends()}
        elif args.command == "estimate-grid":
            from .beat_candidates import estimate_grid_file
            # Use estimate grid file to compute result.
            result = estimate_grid_file(args.input, args.out)
        elif args.command == "estimate-voices":
            from .voice_candidates import estimate_voices_file
            # Use estimate voices file to compute result.
            result = estimate_voices_file(args.piece, args.out)
        elif args.command == "confirm-grid":
            from .time_grid import confirm_grid_file
            # Use confirm grid file to compute result.
            result = confirm_grid_file(args.piece, args.config, args.out)
        elif args.command == "confirm-notation-voices":
            from .notation_voices import confirm_notation_voices_file
            # Use confirm notation voices file to compute result.
            result = confirm_notation_voices_file(args.piece, args.config, args.out)
        elif args.command == "fingering-candidates":
            from .fingering import candidates_file
            # Use candidates file to compute result.
            result = candidates_file(args.piece, args.out, args.limit)
        elif args.command == "confirm-fingerings":
            from .fingering import confirm_file
            # Use confirm file to compute result.
            result = confirm_file(args.piece, args.config, args.out)
        elif args.command == "annotate":
            from .annotations import annotate_file
            # Use annotate file to compute result.
            result = annotate_file(args.piece, args.plan, args.out)
        elif args.command == "revise":
            from .revision import revise_file
            # Use revise file to compute result.
            result = revise_file(args.piece, args.plan, args.out)
        elif args.command == "correct":
            from .correction import correct_file
            # Use correct file to compute result.
            result = correct_file(args.piece, args.plan, args.out)
        elif args.command == "constrain":
            from .constraints import constrain_file
            # Use constrain file to compute result.
            result = constrain_file(args.piece, args.plan, args.out)
        elif args.command == "protect":
            from .protection import protect_file
            # Use protect file to compute result.
            result = protect_file(args.piece, args.plan, args.out)
        else:
            from .model import read_json
            from .revision import compare as compare_versions
            # Use compare versions to compute result.
            result = compare_versions(read_json(args.original), read_json(args.revised))
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    # Machine-readable output must survive Windows redirected console encodings.
    print(json.dumps(result, ensure_ascii=True))
    return 0


# Reject this input when __name__ == '__main__'.
if __name__ == "__main__":
    raise SystemExit(main())

import argparse
import json
import sys

from .pipeline import run_analysis


def main():
    parser = argparse.ArgumentParser(description="Local piano evidence and composition workflow")
    commands = parser.add_subparsers(dest="command", required=True)
    analyze = commands.add_parser("analyze", help="Analyze audio, MIDI or a saved piece.json")
    analyze.add_argument("input")
    analyze.add_argument("--out", required=True, help="New output directory; existing directories are never overwritten")
    analyze.add_argument("--backend", default=None, help="Audio transcription backend (default: basic-pitch)")
    commands.add_parser("backends", help="List registered capabilities without loading models")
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
    annotation = commands.add_parser("annotate", help="Save explicit note labels and persistent locks")
    annotation.add_argument("piece")
    annotation.add_argument("plan")
    annotation.add_argument("--out", required=True)
    constraints = commands.add_parser("constrain", help="Save source-bound preservation and seconds-range constraints")
    constraints.add_argument("piece")
    constraints.add_argument("plan")
    constraints.add_argument("--out", required=True)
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
    args = parser.parse_args()
    try:
        if args.command == "analyze":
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
        else:
            from .model import read_json
            from .revision import compare as compare_versions
            result = compare_versions(read_json(args.original), read_json(args.revised))
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

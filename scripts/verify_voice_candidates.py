"""Actual CLI checks on known symbolic fixtures and a saved reference; no transcription."""
import argparse
from pathlib import Path
import subprocess
import sys

import pretty_midi

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.model import read_json, write_json, sha256


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    evidence = {"scope": "Known synthetic MIDI fixtures and saved 24-note reference; simulated user approval only",
                "real_accuracy_evaluated": False, "fixtures": {}}

    def cli(folder, name, arguments, expected=0):
        result = subprocess.run([sys.executable, "-m", "piano_assistant", *map(str, arguments)],
                                cwd=ROOT, capture_output=True, timeout=120)
        (folder / (name + ".stdout.log")).write_bytes(result.stdout)
        (folder / (name + ".stderr.log")).write_bytes(result.stderr)
        assert result.returncode == expected, result.stderr
        return result

    fixtures = {"single_melody": [[60], [62], [64], [62]],
                "melody_accompaniment": [[48, 72], [50, 74], [48, 76], [47, 74]],
                "crossing": [[60, 72], [64, 68], [68, 64], [72, 60]],
                "hand_overlap": [[60, 62], [61, 63], [62, 64], [63, 65]]}
    for name, groups in fixtures.items():
        folder = out / name
        folder.mkdir()
        midi = pretty_midi.PrettyMIDI()
        piano = pretty_midi.Instrument(0)
        piano.notes = [pretty_midi.Note(80, pitch, i * 0.5, i * 0.5 + 0.4)
                       for i, group in enumerate(groups) for pitch in group]
        midi.instruments.append(piano)
        input_file = folder / "input.mid"
        midi.write(str(input_file))
        cli(folder, "analyze", ["analyze", input_file, "--out", folder / "baseline"])
        source = folder / "baseline/piece.json"
        baseline_midi = folder / "baseline/transcription.mid"
        obj = read_json(source)
        if name == "melody_accompaniment":
            anchors = [{"note_id": obj["notes"][0]["id"], "role": {"value": "melody", "status": "user_confirmed"},
                        "hand": {"value": "right", "status": "user_confirmed"}, "locked": True},
                       {"note_id": obj["notes"][1]["id"], "role": {"value": "inner", "status": "user_confirmed"},
                        "hand": {"value": "left", "status": "user_confirmed"}}]
            write_json(folder / "anchors.json", {"version": "1", "status": "user_confirmed", "updates": anchors})
            cli(folder, "anchors", ["annotate", source, folder / "anchors.json", "--out", folder / "anchored"])
            source = folder / "anchored/piece.json"
            obj = read_json(source)
        fingerprint = sha256(source)
        cli(folder, "estimate", ["estimate-voices", source, "--out", folder / "candidates"])
        candidate = read_json(folder / "candidates/voice_candidates.json")
        draft_file = folder / "candidates/annotation_plan.draft.json"
        draft = read_json(draft_file)
        assert sha256(source) == fingerprint
        ids = [ident for s in candidate["strands"] for ident in s["note_ids"]]
        assert len(ids) == len(set(ids)) == len(obj["notes"])
        cli(folder, "reject-draft", ["annotate", source, draft_file, "--out", folder / "rejected-draft"], 1)
        assert not (folder / "rejected-draft").exists()
        cli(folder, "no-overwrite", ["estimate-voices", source, "--out", folder / "candidates"], 1)
        assert read_json(folder / "candidates/voice_candidates.json") == candidate
        if name in ("crossing", "hand_overlap"):
            assert any(e["status"] == "ambiguous" for e in candidate["links"])
            assert not draft["updates"]
            assert all(r["role"]["value"] is None and r["hand"]["value"] is None for r in candidate["notes"])
        else:
            assert len(candidate["strands"]) == (1 if name == "single_melody" else 2)
            assert draft["updates"]
            if name == "single_melody":
                assert all(r["role"]["value"] == "melody" and r["hand"]["value"] is None for r in candidate["notes"])
            else:
                pitches = {n["id"]: n["pitch"] for n in obj["notes"]}
                assert all(r["role"]["value"] == ("melody" if pitches[r["note_id"]] < 60 else "inner") for r in candidate["notes"])
                assert not {a["note_id"] for a in anchors} & {u["note_id"] for u in draft["updates"]}
            draft["status"] = "user_confirmed"  # Simulated authorization; labels remain candidates.
            write_json(folder / "accepted.json", draft)
            cli(folder, "accept", ["annotate", source, folder / "accepted.json", "--out", folder / "accepted"])
            accepted = read_json(folder / "accepted/piece.json")
            for key in ("notes", "pedals", "source", "engine", "tempo", "meter", "duration_seconds"):
                assert accepted[key] == obj[key]
            saved = {e["note_id"]: e for e in accepted["annotations"]["notes"]}
            assert all(saved[e["note_id"]] == e for e in obj.get("annotations", {}).get("notes", []))
            assert sha256(folder / "accepted/revised.mid") == sha256(baseline_midi)
            cli(folder, "reload", ["analyze", folder / "accepted/piece.json", "--out", folder / "reloaded"])
            assert read_json(folder / "reloaded/piece.json") == accepted
            assert read_json(folder / "reloaded/analysis.json") == read_json(folder / "accepted/analysis.json")
            assert sha256(folder / "reloaded/revised.mid") == sha256(baseline_midi)
            if name == "melody_accompaniment":
                from piano_assistant.constraints import source_reference
                write_json(folder / "locked-edit.json", {"source": source_reference(read_json(folder / 'accepted/piece.json')), "edits": [{"note_id": anchors[0]["note_id"], "set": {"pitch": 49}}]})
                cli(folder, "reject-locked", ["revise", folder / "accepted/piece.json", folder / "locked-edit.json",
                                             "--out", folder / "rejected-lock"], 1)
                assert not (folder / "rejected-lock").exists()
        assert sha256(source) == fingerprint
        evidence["fixtures"][name] = {"notes": len(obj["notes"]), "strands": len(candidate["strands"]),
                                      "ambiguous_links": sum(e["status"] == "ambiguous" for e in candidate["links"]),
                                      "source_unchanged": True, "draft_rejected": True, "output_overwrite_rejected": True,
                                      "accept_reload_midi_verified": name in ("single_melody", "melody_accompaniment")}
    source = ROOT / "work/0.4-A/trial-2/tagged/piece.json"
    original, fingerprint = read_json(source), sha256(source)
    folder = out / "saved_reference"
    folder.mkdir()
    cli(folder, "estimate", ["estimate-voices", source, "--out", folder / "candidates"])
    cli(folder, "reload", ["analyze", source, "--out", folder / "reloaded"])
    assert read_json(folder / "reloaded/piece.json") == original
    assert read_json(folder / "reloaded/analysis.json")["voice_candidates"] == read_json(folder / "candidates/voice_candidates.json")
    assert sha256(source) == fingerprint
    assert sha256(folder / "reloaded/revised.mid") == sha256(source.with_name("revised.mid"))
    assert "声部连续性候选" in (folder / "reloaded/report.md").read_text(encoding="utf-8")
    evidence["saved_reference"] = {"source": str(source), "sha256": fingerprint, "notes": len(original["notes"]),
                                   "piece_annotations_locks_grid_unchanged": True, "midi_bytes_equal": True,
                                   "analysis_candidates_equal": True}
    write_json(out / "verification.json", evidence)
    print(out / "verification.json")


if __name__ == "__main__":
    main()

from pathlib import Path

from .analysis import analyze
from .midi_io import export_midi, import_midi
from .model import read_json, validate_piece, write_json
from .report import critique_context, report_markdown


def save_artifacts(piece, output):
    output = Path(output)
    analysis = analyze(piece)
    write_json(output / "piece.json", piece)
    write_json(output / "analysis.json", analysis)
    export_midi(piece, output / ("revised.mid" if piece["parent_version"] else "transcription.mid"))
    (output / "report.md").write_text(report_markdown(piece, analysis), encoding="utf-8")
    (output / "critique_context.md").write_text(critique_context(piece, analysis), encoding="utf-8")
    write_json(output / "status.json", {"state": "complete", "stage": "evidence_package", "creative_critique": "pending_agent"})
    return {"output": str(output.resolve()), "notes": len(piece["notes"]), "creative_critique": "pending_agent"}


def run_analysis(source, output, backend=None):
    source, output = Path(source), Path(output)
    if not source.is_file():
        raise ValueError("Input file does not exist")
    if backend is not None and source.suffix.lower() in (".mid", ".midi", ".json"):
        raise ValueError("--backend applies only to audio input; MIDI/JSON bypass transcription")
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "status.json", {"state": "running"})
    try:
        if source.suffix.lower() in (".mid", ".midi"):
            piece = import_midi(source)
        elif source.suffix.lower() == ".json":
            piece = validate_piece(read_json(source))
        else:
            from .transcription import transcribe
            piece = transcribe(source, output, backend=backend if backend is not None else "basic-pitch")
        return save_artifacts(piece, output)
    except Exception as exc:
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise

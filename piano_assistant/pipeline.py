"""Run the audio/MIDI/JSON evidence pipeline without overwriting prior output.

This module owns the orchestration boundary: it validates the input kind,
invokes a transcription backend only for audio, and always writes machine
readable status before returning or raising an exception.
"""

from pathlib import Path

from .analysis import analyze
from .midi_io import export_midi, import_midi, MidiExportError, validate_midi_export
from .model import read_json, validate_piece, write_json
from .report import critique_context, report_markdown


def save_artifacts(piece, output):
    """Write one immutable evidence package for a piece without changing it."""
    output = Path(output)
    analysis = analyze(piece)
    write_json(output / "piece.json", piece)
    write_json(output / "analysis.json", analysis)
    midi_status = {"state": "available"}
    try:
        validate_midi_export(piece)
    except MidiExportError as exc:
        midi_status = {"state": "unavailable", "error": str(exc)}
    if midi_status["state"] == "available":
        export_midi(piece, output / ("revised.mid" if piece["parent_version"] else "transcription.mid"))
    (output / "report.md").write_text(report_markdown(piece, analysis), encoding="utf-8")
    (output / "critique_context.md").write_text(critique_context(piece, analysis), encoding="utf-8")
    if midi_status["state"] == "unavailable":
        for name in ("report.md", "critique_context.md"):
            with (output / name).open("a", encoding="utf-8") as stream:
                stream.write("\n\nMIDI 不可导出/试听：" + midi_status["error"] + "。JSON 与分析已保留，需先核对纠错。\n")
    state = "complete" if midi_status["state"] == "available" else "analysis_only"
    write_json(output / "status.json", {"state": state, "stage": "evidence_package", "midi": midi_status,
                                        "creative_critique": "pending_agent"})
    return {"output": str(output.resolve()), "notes": len(piece["notes"]), "state": state,
            "midi": midi_status, "creative_critique": "pending_agent"}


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

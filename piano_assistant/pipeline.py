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


# Save artifacts.
def save_artifacts(piece, output):
    """Write one immutable evidence package for a piece without changing it."""
    # Use path to compute output.
    output = Path(output)
    # Use analyze to compute analysis.
    analysis = analyze(piece)
    # Write json.
    write_json(output / "piece.json", piece)
    # Write json.
    write_json(output / "analysis.json", analysis)
    midi_status = {"state": "available"}
    try:
        # Validate midi export.
        validate_midi_export(piece)
    except MidiExportError as exc:
        midi_status = {"state": "unavailable", "error": str(exc)}
    # Handle the case where midi_status['state'] == 'available'.
    if midi_status["state"] == "available":
        # Export midi.
        export_midi(piece, output / ("revised.mid" if piece["parent_version"] else "transcription.mid"))
    # Write text.
    (output / "report.md").write_text(report_markdown(piece, analysis), encoding="utf-8")
    # Write text.
    (output / "critique_context.md").write_text(critique_context(piece, analysis), encoding="utf-8")
    # Handle the case where midi_status['state'] == 'unavailable'.
    if midi_status["state"] == "unavailable":
        # Process name from ('report.md', 'critique_context.md').
        for name in ("report.md", "critique_context.md"):
            # Keep open on output / name scoped to this block.
            with (output / name).open("a", encoding="utf-8") as stream:
                # Write on stream.
                stream.write("\n\nMIDI 不可导出/试听：" + midi_status["error"] + "。JSON 与分析已保留，需先核对纠错。\n")
    # Choose state based on midi_status['state'] == 'available'.
    state = "complete" if midi_status["state"] == "available" else "analysis_only"
    # Write json.
    write_json(output / "status.json", {"state": state, "stage": "evidence_package", "midi": midi_status,
                                        "creative_critique": "pending_agent"})
    return {"output": str(output.resolve()), "notes": len(piece["notes"]), "state": state,
            "midi": midi_status, "creative_critique": "pending_agent"}


# Run analysis.
def run_analysis(source, output, backend=None):
    source, output = Path(source), Path(output)
    # Reject this input when not source.is_file().
    if not source.is_file():
        raise ValueError("Input file does not exist")
    if backend is not None and source.suffix.lower() in (".mid", ".midi", ".json"):
        raise ValueError("--backend applies only to audio input; MIDI/JSON bypass transcription")
    # Mkdir on output.
    output.mkdir(parents=True, exist_ok=False)
    # Write json.
    write_json(output / "status.json", {"state": "running"})
    try:
        # Handle the case where source.suffix.lower() in ('.mid', '.midi').
        if source.suffix.lower() in (".mid", ".midi"):
            # Use import midi to compute piece.
            piece = import_midi(source)
        elif source.suffix.lower() == ".json":
            # Use validate piece to compute piece.
            piece = validate_piece(read_json(source))
        else:
            from .transcription import transcribe
            # Use transcribe to compute piece.
            piece = transcribe(source, output, backend=backend if backend is not None else "basic-pitch")
        return save_artifacts(piece, output)
    except Exception as exc:
        # Write json.
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise

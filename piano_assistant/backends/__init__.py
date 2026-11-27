"""Lazy backend discovery; importing this module loads no ML runtime."""

import os
from pathlib import Path

from .base import BackendCapabilities

# Use backend capabilities to compute basic pitch.
BASIC_PITCH = BackendCapabilities(
    name="basic-pitch", sample_rate=22050, pedal_estimation=False,
    offset_semantics="acoustic_model_end_may_include_resonance",
    velocity_source="model_activation_proxy", calibrated_confidence=False,
    runtime="onnx", environment=".venv (existing baseline)",
)

# Use backend capabilities to compute transkun.
TRANSKUN = BackendCapabilities(
    name="transkun", sample_rate=44100, pedal_estimation=True,
    offset_semantics="key_release_without_sustain_extension",
    velocity_source="model_prediction", calibrated_confidence=False,
    runtime="pytorch-cpu", environment=".venv-transkun (optional isolated worker)",
)


def transkun_runtime(root):
    """Resolve one backend layout consistently for UI checks and worker execution."""
    root = Path(root)
    if os.environ.get("PIANO_PORTABLE") == "1":
        python = root / "DuET/Runtime/python.exe"
        packages = root / "Transkun/Packages"
    else:
        python = root / ".venv-transkun/Scripts/python.exe"
        packages = root / ".venv-transkun/Lib/site-packages"
    worker = root / "scripts/transkun_worker.py"
    weights = packages / "transkun/pretrained"
    return python, worker, weights


def transkun_parts_present(root):
    """Check for the worker and both model files without importing PyTorch."""
    python, worker, weights = transkun_runtime(root)
    return all(p.is_file() and p.stat().st_size
               for p in (python, worker, weights / "2.0.pt", weights / "2.0.conf"))


def list_backends():
    """Registered implementations, not an assertion that dependencies are installed."""
    return [BASIC_PITCH.to_dict(), TRANSKUN.to_dict()]


# Get backend.
def get_backend(name):
    # Handle the case where name == TRANSKUN.name.
    if name == TRANSKUN.name:
        from .transkun import TranskunBackend
        return TranskunBackend()
    # Reject this input when name != BASIC_PITCH.name.
    if name != BASIC_PITCH.name:
        raise ValueError("Unknown transcription backend: %s. Registered: basic-pitch, transkun. No fallback performed." % name)
    from .basic_pitch import BasicPitchBackend
    return BasicPitchBackend()

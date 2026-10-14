"""Lazy backend discovery; importing this module loads no ML runtime."""

from .base import BackendCapabilities

BASIC_PITCH = BackendCapabilities(
    name="basic-pitch", sample_rate=22050, pedal_estimation=False,
    offset_semantics="acoustic_model_end_may_include_resonance",
    velocity_source="model_activation_proxy", calibrated_confidence=False,
    runtime="onnx", environment=".venv (existing baseline)",
)

TRANSKUN = BackendCapabilities(
    name="transkun", sample_rate=44100, pedal_estimation=True,
    offset_semantics="key_release_without_sustain_extension",
    velocity_source="model_prediction", calibrated_confidence=False,
    runtime="pytorch-cpu", environment=".venv-transkun (optional isolated worker)",
)


def list_backends():
    """Registered implementations, not an assertion that dependencies are installed."""
    return [BASIC_PITCH.to_dict(), TRANSKUN.to_dict()]


def get_backend(name):
    if name == TRANSKUN.name:
        from .transkun import TranskunBackend
        return TranskunBackend()
    if name != BASIC_PITCH.name:
        raise ValueError("Unknown transcription backend: %s. Registered: basic-pitch, transkun. No fallback performed." % name)
    from .basic_pitch import BasicPitchBackend
    return BasicPitchBackend()

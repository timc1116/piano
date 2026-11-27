"""Shared mono audio decoder for transcription backends.

Decoding is separate from transcription so that every backend can request
its own target sample rate while preserving one FFmpeg-based implementation.
"""

from pathlib import Path
import subprocess


# Decode audio.
def decode_audio(source, output, sample_rate=22050):
    """Decode one source to a mono floating-point PCM file and report duration."""
    import imageio_ffmpeg
    import soundfile as sf
    # Run on subprocess.
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error", "-i", str(Path(source).resolve()),
                    "-vn", "-ac", "1", "-ar", str(sample_rate), "-c:a", "pcm_f32le", str(output)],
                   check=True, capture_output=True)
    # Prepare info for this step.
    info = sf.info(str(output))
    # Reject this input when info.frames == 0.
    if info.frames == 0:
        raise ValueError("Audio contains no samples")
    return info.duration

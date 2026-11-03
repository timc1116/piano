"""Run one local ACE-Step Cover from the expressive MIDI-rendered guide."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import torch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ACE_ROOT = PROJECT_ROOT / "work" / "external" / "ACE-Step-1.5"
if str(ACE_ROOT) not in sys.path:
    sys.path.insert(0, str(ACE_ROOT))

from acestep.handler import AceStepHandler  # noqa: E402
from acestep import model_downloader  # noqa: E402
from acestep.inference import GenerationConfig, GenerationParams, generate_music  # noqa: E402
from acestep.llm_inference import LLMHandler  # noqa: E402


OUTPUT_DIR = PROJECT_ROOT / "work" / "midi-conditioned-cover-benchmark" / "ace-cover"
INPUT_AUDIO = PROJECT_ROOT / "work" / "midi-conditioned-cover-benchmark" / "expressive-full-guide.wav"
METRICS_PATH = OUTPUT_DIR / "run-metrics.json"
DURATION = 101.0
SEED = 2601102
PROMPT = (
    "Solo acoustic grand piano only. Follow the source guide's melody, exact expressive "
    "rhythm, rubato, phrase timing, harmony, rests, and full structure very closely. Keep "
    "one clearly singing upper melody over coherent natural piano accompaniment. Preserve "
    "the modest upper-register climax and the complete quiet cadence. Intimate lyrical "
    "piano performance with realistic dynamics. No vocals, drums, bass guitar, strings, "
    "orchestra, synthesizers, pads, electronic textures, sound effects, or non-piano sounds."
)


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    model_downloader.MAIN_MODEL_COMPONENTS = [
        "acestep-v15-turbo", "vae", "Qwen3-Embedding-0.6B"]
    device = os.environ.get("ACESTEP_BENCH_DEVICE", "cpu").strip().lower()
    using_cuda = device.startswith("cuda") and torch.cuda.is_available()
    if using_cuda:
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()

    handler = AceStepHandler()
    llm_handler = LLMHandler()
    init_started = time.perf_counter()
    init_status, init_ok = handler.initialize_service(
        project_root=str(ACE_ROOT),
        config_path="acestep-v15-turbo",
        device=device,
        use_flash_attention=False,
        compile_model=False,
        offload_to_cpu=using_cuda,
        offload_dit_to_cpu=using_cuda,
        quantization="int8_weight_only",
    )
    init_seconds = time.perf_counter() - init_started
    if not init_ok:
        METRICS_PATH.write_text(json.dumps({
            "success": False,
            "phase": "initialization",
            "status": str(init_status),
            "initialization_seconds": init_seconds,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return 2

    params = GenerationParams(
        caption=PROMPT,
        lyrics="[Instrumental]",
        instrumental=True,
        duration=DURATION,
        thinking=False,
        inference_steps=8,
        seed=SEED,
        guidance_scale=7.0,
        task_type="cover",
        src_audio=str(INPUT_AUDIO),
        audio_cover_strength=0.95,
        cover_noise_strength=0.0,
        enable_normalization=True,
        normalization_db=-1.0,
        fade_out_duration=1.5,
    )
    config = GenerationConfig(
        batch_size=1,
        seeds=[SEED],
        use_random_seed=False,
        audio_format="wav",
    )

    started = time.perf_counter()
    result = generate_music(handler, llm_handler, params, config, save_dir=str(OUTPUT_DIR))
    generation_seconds = time.perf_counter() - started
    audios = [{
        "path": str(audio.get("path", "")),
        "sample_rate": audio.get("sample_rate"),
        "key": str(audio.get("key", "")),
    } for audio in result.audios if result.success]
    metrics = {
        "success": bool(result.success),
        "error": str(result.error or ""),
        "provider": "ACE-Step 1.5",
        "model": "acestep-v15-turbo",
        "task_type": "cover",
        "input": str(INPUT_AUDIO.resolve()),
        "input_basis": "MIDI render preserving source performance seconds",
        "duration_seconds": DURATION,
        "seed": SEED,
        "inference_steps": 8,
        "audio_cover_strength": 0.95,
        "cover_noise_strength": 0.0,
        "quantization": "int8_weight_only",
        "device": device,
        "initialization_seconds": init_seconds,
        "generation_seconds": generation_seconds,
        "prompt": PROMPT,
        "outputs": audios,
        "time_costs": result.extra_outputs.get("time_costs", {}) if result.success else {},
    }
    METRICS_PATH.write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=False, indent=2, default=str))
    return 0 if result.success else 3


if __name__ == "__main__":
    raise SystemExit(main())

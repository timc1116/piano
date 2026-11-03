"""Run one frozen ACE-Step continuation benchmark for the authorized 未名 recording."""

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
from acestep.inference import (  # noqa: E402
    GenerationConfig,
    GenerationParams,
    generate_music,
)
from acestep.llm_inference import LLMHandler  # noqa: E402


INPUT_AUDIO = (
    PROJECT_ROOT
    / "work"
    / "open-model-continuation-benchmark"
    / "input"
    / "unnamed-prefix-plus-60s-silence.wav"
)
OUTPUT_DIR = (
    PROJECT_ROOT / "work" / "open-model-continuation-benchmark" / "ace-step"
)
METRICS_PATH = OUTPUT_DIR / "run-metrics.json"

PROMPT = (
    "Solo acoustic piano only. Continue naturally from the intimate rubato piano "
    "performance before its final cadence. Preserve the recognizable main motif, "
    "harmonic language, touch, dynamics, and room character. Develop a new lyrical "
    "passage with richer broken-chord texture and a wider register, reach one modest "
    "expressive peak, then resolve to a complete quiet ending. No vocals, drums, "
    "bass, strings, orchestra, synthesizers, or electronic sounds."
)


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    # Repaint does not use the optional 5 Hz LM. The upstream completeness
    # check nevertheless treats that LM as mandatory, so narrow the check to
    # the three components actually loaded by this frozen benchmark.
    model_downloader.MAIN_MODEL_COMPONENTS = [
        "acestep-v15-turbo",
        "vae",
        "Qwen3-Embedding-0.6B",
    ]
    device = os.environ.get("ACESTEP_BENCH_DEVICE", "cuda").strip().lower()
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
        METRICS_PATH.write_text(
            json.dumps(
                {
                    "success": False,
                    "phase": "initialization",
                    "status": str(init_status),
                    "initialization_seconds": init_seconds,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return 2

    params = GenerationParams(
        caption=PROMPT,
        lyrics="[Instrumental]",
        instrumental=True,
        duration=103.9,
        thinking=False,
        inference_steps=8,
        seed=2601101,
        guidance_scale=7.0,
        task_type="repaint",
        src_audio=str(INPUT_AUDIO),
        repainting_start=43.9,
        repainting_end=103.9,
        chunk_mask_mode="explicit",
        repaint_latent_crossfade_frames=10,
        repaint_wav_crossfade_sec=0.5,
        repaint_mode="balanced",
        repaint_strength=0.5,
        enable_normalization=True,
        normalization_db=-1.0,
        fade_out_duration=1.5,
    )
    config = GenerationConfig(
        batch_size=1,
        seeds=[2601101],
        use_random_seed=False,
        audio_format="wav",
    )

    started = time.perf_counter()
    result = generate_music(
        handler,
        llm_handler,
        params,
        config,
        save_dir=str(OUTPUT_DIR),
    )
    generation_seconds = time.perf_counter() - started

    audios = []
    for audio in result.audios if result.success else []:
        audios.append(
            {
                "path": str(audio.get("path", "")),
                "sample_rate": audio.get("sample_rate"),
                "key": str(audio.get("key", "")),
            }
        )

    metrics = {
        "success": bool(result.success),
        "error": str(result.error or ""),
        "provider": "ACE-Step 1.5",
        "model": "acestep-v15-turbo",
        "task_type": "repaint",
        "source_boundary_seconds": 43.9,
        "requested_continuation_seconds": 60.0,
        "total_output_seconds": 103.9,
        "seed": 2601101,
        "inference_steps": 8,
        "quantization": "int8_weight_only",
        "device": device,
        "offload_to_cpu": using_cuda,
        "offload_dit_to_cpu": using_cuda,
        "initialization_seconds": init_seconds,
        "generation_seconds": generation_seconds,
        "peak_gpu_memory_bytes": int(torch.cuda.max_memory_allocated())
        if using_cuda
        else None,
        "peak_gpu_memory_gib": round(torch.cuda.max_memory_allocated() / 2**30, 3)
        if using_cuda
        else None,
        "prompt": PROMPT,
        "outputs": audios,
        "time_costs": result.extra_outputs.get("time_costs", {})
        if result.success
        else {},
    }
    METRICS_PATH.write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(json.dumps(metrics, ensure_ascii=False, indent=2, default=str))
    return 0 if result.success else 3


if __name__ == "__main__":
    raise SystemExit(main())

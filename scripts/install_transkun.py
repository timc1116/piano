"""Install a separately managed CPU trial environment, preserving the baseline."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--proxy")
    args = parser.parse_args()
    env = os.environ.copy()
    env.update(UV_PYTHON_INSTALL_DIR=str(ROOT / ".runtimes"), UV_PYTHON_BIN_DIR=str(ROOT / ".tools/bin"),
               UV_CACHE_DIR=str(ROOT / ".cache/uv"), UV_HTTP_TIMEOUT="60")
    if args.proxy:
        env.update(HTTP_PROXY=args.proxy, HTTPS_PROXY=args.proxy)
    uv = str(ROOT / ".tools/bin/uv.exe")
    python = str(ROOT / ".venv-transkun/Scripts/python.exe")
    steps = [
        ("python", [uv, "python", "install", "3.11.13"]),
        ("venv", [uv, "venv", ".venv-transkun", "--python", "3.11.13", "--python-preference", "only-managed"]),
        ("torch", [uv, "pip", "install", "--python", python, "torch==2.5.1", "torchaudio==2.5.1", "--index-url", "https://download.pytorch.org/whl/cpu"]),
        ("transkun", [uv, "pip", "install", "--python", python, "--constraint", str(ROOT / "requirements-transkun-windows-py311.lock.txt"), "transkun==2.0.1", "ncls==0.0.68", "--only-binary", "ncls", "numpy==1.26.4", "soundfile==0.12.1", "psutil==7.0.0", "setuptools==75.8.0"]),
    ]
    logs = ROOT / "work/0.2-B" / ("install-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    logs.mkdir(parents=True, exist_ok=True)
    for name, command in steps:
        if name == "venv" and Path(python).exists():
            continue
        print("Starting " + name, flush=True)
        with (logs / ("install-" + name + ".log")).open("w", encoding="utf-8") as log:
            subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=900)
        print("Completed " + name, flush=True)


if __name__ == "__main__":
    main()

"""Optional CPU worker bridge. Never imports torch into the baseline process."""
from pathlib import Path
import subprocess

from ..audio import decode_audio
from ..model import read_json, write_json
from . import TRANSKUN


class TranskunBackend:
    capabilities = TRANSKUN

    def transcribe(self, request):
        root = Path(__file__).resolve().parents[2]
        python = root / ".venv-transkun/Scripts/python.exe"
        if not python.is_file():
            raise RuntimeError("Transkun environment missing; run scripts/install_transkun.py. No fallback performed.")
        decoded = request.output_dir / "decoded.wav"
        decode_audio(request.source, decoded, sample_rate=self.capabilities.sample_rate)
        payload = request.output_dir / "worker-request.json"
        write_json(payload, {"source": str(request.source), "decoded": str(decoded), "output_dir": str(request.output_dir)})
        command = [str(python), str(root / "scripts/transkun_worker.py"), str(payload)]
        with (request.output_dir / "worker.stdout.log").open("w", encoding="utf-8") as out, (request.output_dir / "worker.stderr.log").open("w", encoding="utf-8") as err:
            try:
                result = subprocess.run(command, cwd=root, stdout=out, stderr=err, timeout=600,
                                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("Transkun timed out after 600s; inspect worker logs. No fallback performed.") from exc
        if result.returncode:
            raise RuntimeError("Transkun worker failed (exit %s); inspect worker.stderr.log. No fallback performed." % result.returncode)
        return read_json(request.output_dir / "worker-piece.json")

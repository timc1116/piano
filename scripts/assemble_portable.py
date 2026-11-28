"""Assemble a new ZIP from fresh, verified build inputs; never inspect installed Pythons or user projects."""
import argparse
import hashlib
import json
import shutil
import subprocess
import zipfile
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
MODEL_SHA = '89e07104358ca55ed3c8048c3d83b224c28e4ee0aa59e76a0ab0a9189ad114e0'
MODEL_REV = '27e1ed4d66c5e36fdc656517317ffeb65e6fc58e'
CODE_REV = 'ba5a21466fba4c70c60e851cff65ae47c96de963'
MEDIA = {'.mid','.midi','.wav','.mp3','.m4a','.flac','.ogg','.musicxml','.mxl','.piano','.krn','.abc','.capx'}
def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()

def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)

def runtime(source, dest, *, version=None):
    for path in source.rglob('*'):
        if not path.is_file():
            continue
        rel = path.relative_to(source)
        parts = [p.lower() for p in rel.parts]
        if '__pycache__' in parts or path.suffix.lower() in MEDIA | {'.pyc','.pyo','.pdb'}:
            continue
        if path.name in ('direct_url.json','CACHEDIR.TAG') or parts[0] in ('scripts','include','libs','bin'):
            continue
        if 'music21' in parts and 'corpus' in parts and path.suffix.lower() != '.py' and not path.name.lower().startswith(('license','copying','copyright','readme')):
            continue
        if 'torch' in parts and 'include' in parts:
            continue
        copy(path, dest/rel)
    if version:
        # ._pth isolates both the GUI and its "-m piano_assistant" child from host installs.
        paths = ['.', 'DLLs', 'Lib', 'Lib/site-packages']
        if version == '39':
            paths.append('..')
        (dest / f'python{version}._pth').write_text('\n'.join(paths + ['import site','']), encoding='ascii')

def core(build, stage):
    stage.mkdir()
    manifest = json.loads((build/'dependencies.json').read_text())
    for item in manifest:
        if sha(build/'wheels'/item['filename']) != item['sha256']:
            raise ValueError(item['filename'])
    runtime(build/'Runtime', stage/'Runtime', version='39')
    runtime(build/'UIRuntime', stage/'.ui-runtime/site-packages')
    # Include only committed product files plus the r5 renderer, from the working tree.
    files = subprocess.check_output(['git','ls-files','-z','piano_assistant'], cwd=ROOT).decode().split('\0')
    font_dir = ROOT/'piano_assistant/fonts'
    for name in ('Leipzig.otf','LICENSE.txt','FONTLOG.txt'):
        copy(font_dir/name,stage/'piano_assistant/fonts'/name)
    for name in filter(None, files + ['piano_assistant/score_renderer.py']):
        if name.startswith('piano_assistant/fonts/'):
            continue
        if Path(name).suffix not in {'.py','.js','.qml','.ts','.qm','.json'}:
            raise ValueError(name)
        copy(ROOT/name, stage/name)
    for name in ('run_workspace.py','portable_workspace.py','transkun_worker.py','inspect_suno_mcp.py'):
        copy(ROOT/'scripts'/name, stage/'scripts'/name)
    for name in ('Open Piano.vbs','START HERE.txt'):
        copy(ROOT/'release/portable'/name, stage/name)
    copy(ROOT/'release/portable/NOTICES.txt',stage/'Third Party/NOTICES.txt')
    for notice in (build/'Notices').iterdir():
        copy(notice,stage/'Third Party'/notice.name)
    for name in ('requirements-windows-py39.lock.txt','requirements-ui.txt'):
        copy(ROOT/name,stage/'Third Party'/name)
    for dll in vc_libraries(build):
        copy(dll, stage/'Runtime'/dll.name)

def vc_libraries(build):
    qt = build/'UIRuntime/PySide6'
    return [*qt.glob('msvcp140*.dll'),*qt.glob('vcruntime140*.dll'),qt/'concrt140.dll']

def duet(build,stage):
    if sha(build/'Model/model.safetensors') != MODEL_SHA:
        raise ValueError('DuET weight checksum mismatch')
    runtime(build/'DuetPython', stage/'DuET/Runtime', version='311')
    for dll in vc_libraries(build):
        copy(dll, stage/'DuET/Runtime'/dll.name)
    for name in ('model.safetensors','config.json','LICENSE-MODEL','README.md'):
        copy(build/'Model'/name,stage/'DuET/Model'/name)
    source = build/'upstream'/('DuET-'+CODE_REV)
    for src, dst in [('LICENSE','DuET-LICENSE'), ('THIRD_PARTY_NOTICES.md','DuET-THIRD-PARTY-NOTICES.md')]:
        copy(source/src,stage/'Third Party'/dst)
    deps = json.loads((build/'dependencies.json').read_text())
    for item in json.loads((build/'duet-dependencies.json').read_text(encoding='utf-8'))['install']:
        download = item['download_info']
        deps.append(dict(package=item['metadata']['name'], version=item['metadata']['version'],
                         url=download['url'], sha256=download['archive_info']['hashes']['sha256']))
    torch = next((build/'torch-wheel').glob('torch*.whl'))
    deps.append(dict(package='torch',version='2.5.1+cpu',filename=torch.name,sha256=sha(torch),
                     url='https://download.pytorch.org/whl/cpu/'+torch.name.replace('+','%2B')))
    for v in ('39','311'):
        deps.append(dict(package='CPython',archive='python'+v+'.tar.gz',sha256=sha(build/('python'+v+'.tar.gz')),
                         source='https://github.com/astral-sh/python-build-standalone/releases/tag/20251014'))
    deps.extend([dict(package='DuET inference',revision=CODE_REV,sha256=sha(build/'duet.zip')),
                 dict(package='DuET model',revision=MODEL_REV,sha256=MODEL_SHA)])
    (stage/'Third Party/Build-Inputs.json').write_text(json.dumps(deps,indent=2),encoding='utf8')

TRANSKUN_WHEEL_SHA = "7d7f5bf88b0d21f7da0415b089cff3bcbcbdda04e1a3c9719964947942c859fe"
TRANSKUN_WEIGHT_SHA = "50a80010effc2a59ffcd068a95cd2b29bd7f23a27a3515bc3ccd209c89a3d44c"
TRANSKUN_CONFIG_SHA = "d3d989214eb148230ee5df476d994dcde6af595904d3f968f1221d2e3bea5ac6"


def transkun(inputs, stage):
    """Bundle the pinned worker overlay without duplicating CPU Python or Torch."""
    source = inputs / "Packages"
    packages = stage / "Transkun/Packages"
    manifest = stage / "Third Party/Build-Inputs.json"
    if packages.exists() or not (stage / "DuET/Runtime/python.exe").is_file():
        raise ValueError("Build DuET first, then add Transkun once to a fresh stage.")
    assets = source / "transkun/pretrained"
    for path, expected in [(assets / "2.0.pt", TRANSKUN_WEIGHT_SHA),
                           (assets / "2.0.conf", TRANSKUN_CONFIG_SHA)]:
        if sha(path) != expected:
            raise ValueError("Transkun asset checksum mismatch: " + path.name)
    if not (source / "transkun-2.0.1.dist-info/LICENSE").is_file():
        raise ValueError("Missing original Transkun license.")
    if not (source / "torchaudio/__init__.py").is_file():
        raise ValueError("Missing bundled torchaudio.")
    if (source / "torch").exists() or list(source.glob("torch-*.dist-info")):
        raise ValueError("The Transkun overlay must not replace bundled Torch.")
    deps = []
    for report in ("transkun-install.json", "torchaudio-install.json"):
        for item in json.loads((inputs / report).read_text(encoding="utf8"))["install"]:
            download = item["download_info"]
            entry = dict(package=item["metadata"]["name"], version=item["metadata"]["version"],
                         sha256=download["archive_info"]["hashes"]["sha256"])
            url = urlsplit(download["url"])
            if url.scheme == "file":
                # pip records the absolute build-machine wheelhouse in offline install reports.
                filename = Path(unquote(url.path)).name
                if not filename.endswith(".whl") or sha(inputs / "wheelhouse" / filename) != entry["sha256"]:
                    raise ValueError("Offline wheel does not match pip's report: " + filename)
                entry["filename"] = filename
            else:
                entry["url"] = download["url"]
            deps.append(entry)
    indexed = {re.sub(r"[-_.]+", "-", item["package"].lower()): item for item in deps}
    if indexed.get("transkun", {}).get("sha256") != TRANSKUN_WHEEL_SHA:
        raise ValueError("Transkun dependency report does not match the pinned upstream wheel.")
    if indexed.get("torchaudio", {}).get("version") != "2.5.1+cpu":
        raise ValueError("The CPU torchaudio build must match shipped CPU Torch.")
    for line in (ROOT / "requirements-transkun-windows-py311.lock.txt").read_text(encoding="utf8").splitlines():
        if line and not line.startswith("#"):
            name, version = line.split("==")
            if name != "torch" and indexed.get(name, {}).get("version") != version:
                raise ValueError("Missing or wrong Transkun dependency: " + name)
    runtime(source, packages)
    copy(ROOT / "requirements-transkun-windows-py311.lock.txt",
         stage / "Third Party/requirements-transkun-windows-py311.lock.txt")
    main_deps = json.loads(manifest.read_text(encoding="utf8"))
    if not any(x.get("package") == "torch" and x.get("version") == "2.5.1+cpu" for x in main_deps):
        raise ValueError("Missing matching CPU Torch in the core build.")
    main_deps.extend(dict(item, component="Transkun") for item in deps)
    manifest.write_text(json.dumps(main_deps, indent=2), encoding="utf8")


def archive(stage,out):
    for required in ('Open Piano.vbs','Runtime/python.exe','DuET/Runtime/python.exe','DuET/Model/model.safetensors','Transkun/Packages/transkun/pretrained/2.0.pt','Transkun/Packages/torchaudio/__init__.py','Third Party/Build-Inputs.json'):
        if not (stage/required).is_file():
            raise FileNotFoundError(required)
    tmp=out.with_suffix('.partial')
    if out.exists():
        raise FileExistsError(out)
    with zipfile.ZipFile(tmp,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for path in sorted(stage.rglob('*')):
            if not path.is_file():
                continue
            relative = path.relative_to(stage)
            if 'torch' in relative.parts and path.suffix.lower() == '.lib':
                continue
            if 'music21' in relative.parts and path.suffix.lower() in ('.xml','.mei'):
                continue
            if '__pycache__' in relative.parts or path.suffix in ('.pyc','.pyo'):
                continue
            z.write(path,relative.as_posix())
    tmp.rename(out)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['core','duet','transkun','archive'])
    parser.add_argument('build',type=Path)
    parser.add_argument('stage',type=Path)
    parser.add_argument('--zip',type=Path)
    args=parser.parse_args()
    if args.action=='archive':
        if not args.zip:
            parser.error('--zip is required')
        archive(args.stage,args.zip)
    else:
        {'core':core,'duet':duet,'transkun':transkun}[args.action](args.build,args.stage)


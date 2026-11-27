"""Assemble a new ZIP from fresh, verified build inputs; never inspect installed Pythons or user projects."""
import argparse
import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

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

def archive(stage,out):
    for required in ('Open Piano.vbs','Runtime/python.exe','DuET/Runtime/python.exe','DuET/Model/model.safetensors','Third Party/Build-Inputs.json'):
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
    parser.add_argument('action',choices=['core','duet','archive'])
    parser.add_argument('build',type=Path)
    parser.add_argument('stage',type=Path)
    parser.add_argument('--zip',type=Path)
    args=parser.parse_args()
    if args.action=='archive':
        if not args.zip:
            parser.error('--zip is required')
        archive(args.stage,args.zip)
    else:
        {'core':core,'duet':duet}[args.action](args.build,args.stage)


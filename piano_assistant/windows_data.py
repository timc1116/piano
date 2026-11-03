"""Windows release data roots and conservative legacy-data migration."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import uuid


ENV_NAME = 'PIANO_ASSISTANT_DATA_ROOT'
PRESERVED = ('work/user-projects', 'work/user-samples', 'work/.chatgpt-auth')
REBUILDABLE = ('.cache',)


def install_root():
    return Path(__file__).resolve().parent.parent


def data_root(root=None):
    value = os.environ.get(ENV_NAME)
    return Path(value).expanduser().resolve() if value else Path(root or install_root()).resolve()


def data_path(relative, root=None):
    return data_root(root) / Path(relative)


def _inventory(path):
    path = Path(path)
    if not path.exists():
        return None
    digest = hashlib.sha256()
    files = []
    candidates = [path] if path.is_file() else sorted(p for p in path.rglob('*') if p.is_file())
    base = path.parent if path.is_file() else path
    for item in candidates:
        relative = item.relative_to(base).as_posix()
        file_hash = hashlib.sha256(item.read_bytes()).hexdigest()
        files.append({'path': relative, 'bytes': item.stat().st_size, 'sha256': file_hash})
        digest.update(relative.encode('utf-8'))
        digest.update(bytes.fromhex(file_hash))
    return {'file_count': len(files), 'sha256': digest.hexdigest(), 'files': files}


def migrate_legacy_data(source_root, target_root):
    """Copy verified legacy data without deleting or overwriting either side."""
    source_root, target_root = Path(source_root).resolve(), Path(target_root).resolve()
    if source_root == target_root:
        raise ValueError('source and target data roots must differ')
    result = {'schema': 'windows_data_migration_1', 'source_root': str(source_root),
              'target_root': str(target_root), 'source_deleted': False, 'items': []}
    target_root.mkdir(parents=True, exist_ok=True)
    pending = []
    for relative in PRESERVED + REBUILDABLE:
        source, target = source_root / relative, target_root / relative
        source_info = _inventory(source)
        kind = 'preserved_user_data' if relative in PRESERVED else 'rebuildable_cache'
        row = {'relative': relative, 'kind': kind, 'status': 'absent'}
        if source_info is None:
            result['items'].append(row)
            continue
        target_info = _inventory(target)
        if target_info is not None:
            if target_info == source_info:
                row.update(status='already_copied', inventory=source_info)
                result['items'].append(row)
                continue
            if kind == 'rebuildable_cache':
                row.update(status='cache_conflict_preserved_both', source_inventory=source_info,
                           target_inventory=target_info)
                result['items'].append(row)
                continue
            raise FileExistsError('refusing to overwrite different preserved data: ' + str(target))
        row.update(status='pending_copy', inventory=source_info)
        pending.append((relative, source, target, source_info, row))
        result['items'].append(row)

    staging_root = target_root / ('.migration-' + uuid.uuid4().hex)
    created = []
    try:
        for relative, source, _target, source_info, _row in pending:
            staging = staging_root / relative
            staging.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(str(source), str(staging))
            else:
                shutil.copy2(str(source), str(staging))
            if _inventory(staging) != source_info:
                raise OSError('copied data failed inventory verification: ' + relative)
        for relative, _source, target, _source_info, row in pending:
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(str(staging_root / relative), str(target))
            created.append(target)
            row['status'] = 'copied_verified'
    except Exception:
        for target in reversed(created):
            if target.is_dir():
                shutil.rmtree(str(target))
            elif target.exists():
                target.unlink()
        raise
    finally:
        if staging_root.exists():
            shutil.rmtree(str(staging_root))
    result['state'] = 'complete'
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('source_root')
    parser.add_argument('target_root')
    parser.add_argument('--out')
    args = parser.parse_args(argv)
    result = migrate_legacy_data(args.source_root, args.target_root)
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.out:
        output = Path(args.out)
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_name(output.name + '.tmp')
        temporary.write_text(encoded, encoding='utf-8')
        os.replace(str(temporary), str(output))
    print(encoded, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

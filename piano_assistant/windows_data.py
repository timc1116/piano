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


# Install root.
def install_root():
    return Path(__file__).resolve().parent.parent


def data_root(root=None):
    # Look up ENV_NAME on environ for value.
    value = os.environ.get(ENV_NAME)
    return Path(value).expanduser().resolve() if value else Path(root or install_root()).resolve()


def data_path(relative, root=None):
    return data_root(root) / Path(relative)


def portable():
    return os.environ.get('PIANO_PORTABLE') == '1'


def workspace_settings(organization, name):
    from PySide6.QtCore import QSettings
    if portable():
        return QSettings(str(data_path(name + '.ini')), QSettings.IniFormat)
    return QSettings(organization, name)


def _inventory(path):
    # Use path to compute path.
    path = Path(path)
    # Exit early when not path.exists().
    if not path.exists():
        return None
    # Use sha256 on hashlib to compute digest.
    digest = hashlib.sha256()
    files = []
    # Choose candidates based on path.is_file().
    candidates = [path] if path.is_file() else sorted(p for p in path.rglob('*') if p.is_file())
    # Choose base based on path.is_file().
    base = path.parent if path.is_file() else path
    # Process item from candidates.
    for item in candidates:
        # Use as posix to compute relative.
        relative = item.relative_to(base).as_posix()
        # Use hexdigest to compute file hash.
        file_hash = hashlib.sha256(item.read_bytes()).hexdigest()
        # Collect this entry in files.
        files.append({'path': relative, 'bytes': item.stat().st_size, 'sha256': file_hash})
        # Merge these entries into digest.
        digest.update(relative.encode('utf-8'))
        # Merge these entries into digest.
        digest.update(bytes.fromhex(file_hash))
    return {'file_count': len(files), 'sha256': digest.hexdigest(), 'files': files}


def migrate_legacy_data(source_root, target_root):
    """Copy verified legacy data without deleting or overwriting either side."""
    source_root, target_root = Path(source_root).resolve(), Path(target_root).resolve()
    # Reject this input when source_root == target_root.
    if source_root == target_root:
        raise ValueError('source and target data roots must differ')
    result = {'schema': 'windows_data_migration_1', 'source_root': str(source_root),
              'target_root': str(target_root), 'source_deleted': False, 'items': []}
    # Mkdir on target root.
    target_root.mkdir(parents=True, exist_ok=True)
    pending = []
    # Process relative from PRESERVED + REBUILDABLE.
    for relative in PRESERVED + REBUILDABLE:
        source, target = source_root / relative, target_root / relative
        # Use inventory to compute source info.
        source_info = _inventory(source)
        # Choose kind based on relative in PRESERVED.
        kind = 'preserved_user_data' if relative in PRESERVED else 'rebuildable_cache'
        row = {'relative': relative, 'kind': kind, 'status': 'absent'}
        # Handle a missing source info.
        if source_info is None:
            # Collect row in result['items'].
            result['items'].append(row)
            continue
        # Use inventory to compute target info.
        target_info = _inventory(target)
        # Use the available target info.
        if target_info is not None:
            # Handle the case where target_info == source_info.
            if target_info == source_info:
                # Merge these entries into row.
                row.update(status='already_copied', inventory=source_info)
                # Collect row in result['items'].
                result['items'].append(row)
                continue
            # Handle the case where kind == 'rebuildable_cache'.
            if kind == 'rebuildable_cache':
                # Merge these entries into row.
                row.update(status='cache_conflict_preserved_both', source_inventory=source_info,
                           target_inventory=target_info)
                # Collect row in result['items'].
                result['items'].append(row)
                continue
            raise FileExistsError('refusing to overwrite different preserved data: ' + str(target))
        # Merge these entries into row.
        row.update(status='pending_copy', inventory=source_info)
        # Collect this entry in pending.
        pending.append((relative, source, target, source_info, row))
        # Collect row in result['items'].
        result['items'].append(row)

    # Divide to calculate staging root.
    staging_root = target_root / ('.migration-' + uuid.uuid4().hex)
    created = []
    try:
        # Process relative, source, target, source info, row from pending.
        for relative, source, _target, source_info, _row in pending:
            # Divide to calculate staging.
            staging = staging_root / relative
            # Mkdir on parent.
            staging.parent.mkdir(parents=True, exist_ok=True)
            # Handle the case where source.is_dir().
            if source.is_dir():
                # Copytree on shutil.
                shutil.copytree(str(source), str(staging))
            else:
                # Copy2 on shutil.
                shutil.copy2(str(source), str(staging))
            # Reject this input when _inventory(staging) != source_info.
            if _inventory(staging) != source_info:
                raise OSError('copied data failed inventory verification: ' + relative)
        # Process relative, source, target, source info, row from pending.
        for relative, _source, target, _source_info, row in pending:
            # Mkdir on parent.
            target.parent.mkdir(parents=True, exist_ok=True)
            # Replace on os.
            os.replace(str(staging_root / relative), str(target))
            # Collect target in created.
            created.append(target)
            row['status'] = 'copied_verified'
    except Exception:
        # Process target from reversed(created).
        for target in reversed(created):
            # Handle the case where target.is_dir().
            if target.is_dir():
                # Rmtree on shutil.
                shutil.rmtree(str(target))
            elif target.exists():
                # Unlink on target.
                target.unlink()
        raise
    finally:
        # Handle the case where staging_root.exists().
        if staging_root.exists():
            # Rmtree on shutil.
            shutil.rmtree(str(staging_root))
    result['state'] = 'complete'
    return result


def main(argv=None):
    # Use argument parser on argparse to compute parser.
    parser = argparse.ArgumentParser()
    # Add argument on parser.
    parser.add_argument('source_root')
    # Add argument on parser.
    parser.add_argument('target_root')
    # Add argument on parser.
    parser.add_argument('--out')
    # Use parse args on parser to compute args.
    args = parser.parse_args(argv)
    # Use migrate legacy data to compute result.
    result = migrate_legacy_data(args.source_root, args.target_root)
    # Combine the values for encoded.
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    # Handle the case where args.out.
    if args.out:
        # Use path to compute output.
        output = Path(args.out)
        # Mkdir on parent.
        output.parent.mkdir(parents=True, exist_ok=True)
        # Use with name on output to compute temporary.
        temporary = output.with_name(output.name + '.tmp')
        # Write text on temporary.
        temporary.write_text(encoded, encoding='utf-8')
        # Replace on os.
        os.replace(str(temporary), str(output))
    print(encoded, end='')
    return 0


# Reject this input when __name__ == '__main__'.
if __name__ == '__main__':
    raise SystemExit(main())

"""Create a deterministic UTF-8 ZIP from an already-whitelisted stage tree."""

import argparse
from pathlib import Path
import zipfile


def build(stage, archive):
    stage, archive = Path(stage).resolve(), Path(archive).resolve()
    if not stage.is_dir():
        raise ValueError('Release stage does not exist')
    if archive.exists():
        raise FileExistsError(archive)
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(archive), 'x', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=9) as target:
        for path in sorted(stage.rglob('*'), key=lambda item: item.as_posix()):
            if path.is_file():
                target.write(str(path), (Path(stage.name) / path.relative_to(stage)).as_posix())
    return archive


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('stage')
    parser.add_argument('archive')
    args = parser.parse_args()
    print(build(args.stage, args.archive))


if __name__ == '__main__':
    main()

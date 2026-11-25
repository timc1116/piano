"""Separate process for the already-vetted local DuET runtime; no network or installs."""
from pathlib import Path
import sys
import os

def _offline(event, args):
    if event in ('socket.connect', 'socket.getaddrinfo', 'socket.sendto'):
        raise PermissionError('DuET score generation is offline only')
sys.addaudithook(_offline)
for library in os.environ.get('PIANO_DUET_LIBRARIES', '').split(os.pathsep):
    if library:
        sys.path.append(library)


def preview(xml):
    import resvg_py
    import verovio

    toolkit = verovio.toolkit()
    options = dict(pageWidth=2100, pageHeight=2970, scale=45, adjustPageHeight=False,
                   breaks='auto', header='none', footer='none', font='Leipzig')
    if not toolkit.setOptions(options) or not toolkit.loadData(xml.read_text(encoding='utf-8-sig')):
        raise ValueError('Cannot engrave this score with the local Verovio renderer')
    count = toolkit.getPageCount()
    if not 1 <= count <= 100:
        raise ValueError('Unexpected DuET preview page count')
    for i in range(1, count + 1):
        svg = toolkit.renderToSVG(i)
        png = resvg_py.svg_to_bytes(svg_string=svg, zoom=2, background='white',
                                    font_files=[os.environ['PIANO_DUET_FONT']] if os.environ.get('PIANO_DUET_FONT') else [])
        if not png.startswith(b'\x89PNG\r\n\x1a\n'):
            raise ValueError('DuET preview rasterization returned an invalid PNG')
        (xml.parent / f'duet-page-{i:03d}.png').write_bytes(png)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--preview':
        preview(Path(sys.argv[2]))
    else:
        from duet.cli import main
        raise SystemExit(main())

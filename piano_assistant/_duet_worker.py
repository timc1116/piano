"""Separate process for the already-vetted local DuET runtime; no network or installs."""
from pathlib import Path
import sys
import os

def _offline(event, args):
    if event in ('socket.connect', 'socket.getaddrinfo', 'socket.sendto'):
        raise PermissionError('DuET score generation is offline only')
# Addaudithook on sys.
sys.addaudithook(_offline)
# Process each library.
for library in os.environ.get('PIANO_DUET_LIBRARIES', '').split(os.pathsep):
    # Handle the case where library.
    if library:
        # Collect library in path.
        sys.path.append(library)


# Preview.
def preview(xml):
    import resvg_py
    import verovio

    # Prepare toolkit for this step.
    toolkit = verovio.toolkit()
    # Snapshot options as a dict.
    options = dict(pageWidth=2100, pageHeight=2970, scale=45, adjustPageHeight=False,
                   breaks='auto', header='none', footer='none', font='Leipzig')
    if not toolkit.setOptions(options) or not toolkit.loadData(xml.read_text(encoding='utf-8-sig')):
        raise ValueError('Cannot engrave this score with the local Verovio renderer')
    # Use get page count on toolkit to compute count.
    count = toolkit.getPageCount()
    # Reject this input when not 1 <= count <= 100.
    if not 1 <= count <= 100:
        raise ValueError('Unexpected DuET preview page count')
    # Process i from range(1, count + 1).
    for i in range(1, count + 1):
        # Use render to svg on toolkit to compute svg.
        svg = toolkit.renderToSVG(i)
        # Use svg to bytes on resvg py to compute png.
        png = resvg_py.svg_to_bytes(svg_string=svg, zoom=2, background='white',
                                    font_files=[os.environ['PIANO_DUET_FONT']] if os.environ.get('PIANO_DUET_FONT') else [])
        # Reject this input when not png.startswith(b'\x89PNG\r\n\x1a\n').
        if not png.startswith(b'\x89PNG\r\n\x1a\n'):
            raise ValueError('DuET preview rasterization returned an invalid PNG')
        # Write bytes.
        (xml.parent / f'duet-page-{i:03d}.png').write_bytes(png)


# Handle the case where __name__ == '__main__'.
if __name__ == '__main__':
    # Handle the case where len(sys.argv) == 3 and sys.argv[1] == '--preview'.
    if len(sys.argv) == 3 and sys.argv[1] == '--preview':
        # Preview.
        preview(Path(sys.argv[2]))
    else:
        from duet.cli import main
        raise SystemExit(main())

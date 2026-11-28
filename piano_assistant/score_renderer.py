"""Render existing MusicXML without the MuseScore GUI or DuET model."""
from pathlib import Path
from tempfile import TemporaryDirectory


def render_pages(xml, cancel=None, dpi=150):
    """Return complete PNG pages; leave the submitted MusicXML untouched."""
    # Import optional wheels only when this renderer is actually needed.
    try:
        import resvg_py
        import verovio
    except ImportError as exc:
        raise ValueError('Built-in score renderer is missing. Run Install or Repair Piano.vbs.') from exc

    # Use the font and engraving resources that are shipped inside the Verovio wheel.
    xml = Path(xml)
    resources = Path(verovio.__file__).resolve().with_name('data')
    # The Windows wheel's font loader accepts a relative path under a Unicode install folder.
    if resources.is_relative_to(Path.cwd()):
        resources = resources.relative_to(Path.cwd())
    toolkit = verovio.toolkit(False)
    if not toolkit.setResourcePath(str(resources)):
        raise ValueError('Verovio could not load the bundled notation fonts.')
    options = dict(pageWidth=2100, pageHeight=2970, scale=45, adjustPageHeight=False,
                   breaks='auto', header='none', footer='none', font='Leipzig')
    if not toolkit.setOptions(options) or not toolkit.loadData(xml.read_text(encoding='utf-8-sig')):
        raise ValueError('Verovio could not read this MusicXML score.')

    # Bound the job and publish pages only after every page has been rasterized.
    pages = toolkit.getPageCount()
    if not 1 <= pages <= 100:
        raise ValueError('The score needs more preview pages than supported.')
    with TemporaryDirectory(prefix='preview-', dir=xml.parent) as tmp:
        staged = []
        for i in range(1, pages + 1):
            if cancel is not None and cancel.is_set():
                raise RuntimeError('Score preview cancelled.')
            svg = toolkit.renderToSVG(i)
            font = Path(__file__).with_name('fonts') / 'Leipzig.otf'
            png = resvg_py.svg_to_bytes(svg_string=svg, zoom=max(1, round(dpi/90)),
                                        background='white', font_files=[str(font)])
            if not png.startswith(b'\x89PNG\r\n\x1a\n'):
                raise ValueError('Verovio returned an invalid score image.')
            page = Path(tmp) / f'verovio-page-{i:03d}.png'
            page.write_bytes(png)
            staged.append(page)
        if cancel is not None and cancel.is_set():
            raise RuntimeError('Score preview cancelled.')
        return [page.replace(xml.parent / page.name) for page in staged]

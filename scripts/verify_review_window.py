"""Exercise actual desktop callbacks on a disposable copy; close on completion."""
import argparse
from pathlib import Path
import shutil
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from piano_assistant.model import sha256, write_json
from piano_assistant import project_store as store
from piano_assistant.review_ui import ReviewWindow, create_root, messagebox


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    path = args.out/'ui-test.piano'
    before = sha256(args.project)
    shutil.copyfile(args.project, path)
    initial = store.inspect_project(path)
    root = create_root()
    window = ReviewWindow(root, path)
    original_ask = messagebox.askyesno
    messagebox.askyesno = lambda *a, **k: True  # Scripted diagnostic actions, not listening confirmation.
    try:
        root.update()
        window.reason.set('Automated desktop callback check; not human listening')
        window.reviewer.set('automated UI verification')
        window.save_protection('range')
        ident = window.session.piece['notes'][0]['id']
        window.notes.selection_set(ident)
        window.select_note()
        old_velocity = int(window.fields['velocity'].get())
        window.fields['velocity'].set(str(old_velocity-1 if old_velocity > 1 else 2))
        window.correct('update')
        assert next(n for n in window.session.piece['notes'] if n['id'] == ident)['velocity'] != old_velocity
        old_ids = {n['id'] for n in window.session.piece['notes']}
        pitch = next(p for p in range(128) if p not in {n['pitch'] for n in window.session.piece['notes']})
        for k, value in dict(pitch=pitch, start=.1, end=.2, velocity=40).items():
            window.fields[k].set(str(value))
        window.correct('add')
        added = ({n['id'] for n in window.session.piece['notes']} - old_ids).pop()
        window.notes.selection_set(added)
        window.correct('delete')
        assert {n['id'] for n in window.session.piece['notes']} == old_ids
        window.notes.selection_set(ident)
        window.save_protection('note')
        window.notes.selection_set(ident)
        window.select_note()
        window.fields['velocity'].set('90')
        locked = path.read_bytes()
        try:
            window.correct('update')
        except ValueError as exc:
            assert 'locked' in str(exc)
        else:
            raise AssertionError('Locked UI edit was accepted')
        assert path.read_bytes() == locked
        window.notes.selection_set(ident)
        window.save_protection('unlock')
        window.version.set(initial['head'])
        window.select_version()
        window.restore()
        assert store.inspect_project(path)['head'] == initial['head']
        window.review('skipped')
        assert store.inspect_project(path)['review_status'] == 'not_verified'
        root.update()
        # Every action button must be inside the client area, including bottom
        # review controls. This catches high-DPI clipping rather than counting widgets.
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)
        buttons = []
        for widget in descendants(root):
            if widget.winfo_class() == 'TButton':
                x, y = widget.winfo_rootx()-root.winfo_rootx(), widget.winfo_rooty()-root.winfo_rooty()
                assert x >= 0 and y >= 0 and x+widget.winfo_width() <= root.winfo_width(), widget.cget('text')
                assert y+widget.winfo_height() <= root.winfo_height(), widget.cget('text')
                buttons.append(widget.cget('text'))
            if widget.winfo_class() == 'TLabel' and str(widget.cget('textvariable')) == str(window.message):
                assert widget.winfo_rooty()+widget.winfo_height() <= root.winfo_rooty()+root.winfo_height(), 'Status message clipped'
        from PIL import ImageGrab
        ImageGrab.grab(bbox=(root.winfo_rootx(), root.winfo_rooty(), root.winfo_rootx()+root.winfo_width(),
                             root.winfo_rooty()+root.winfo_height())).save(args.out/'desktop.png')
        assert sha256(args.project) == before
        assert store.inspect_project(path)['assets'] == initial['assets']
        write_json(args.out/'verification.json', dict(
            actions=['update', 'add', 'delete', 'lock', 'reject_locked_edit', 'unlock', 'restore', 'skip_review'],
            visible_buttons=buttons, source_unchanged=True, assets_unchanged=True, human_review=False,
            screenshot=str(args.out/'desktop.png')))
        print('Desktop callback and layout verification passed')
    finally:
        messagebox.askyesno = original_ask
        window.close()


if __name__ == '__main__':
    main()

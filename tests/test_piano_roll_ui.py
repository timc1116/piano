import pytest
from types import SimpleNamespace
from piano_assistant.review_ui import ReviewWindow, create_root
from tests.test_project_store import inputs, project


class Player:
    device_name='test'
    def stop(self): pass
    def close(self): pass
    def status(self): return {'mode':'playing','position_ms':500}


def test_roll_window_events_save_and_layout(project):
    root=create_root()
    w=ReviewWindow(root,project,player_factory=Player, language='zh')
    try:
        root.update()
        roll=w.roll
        a,b,c,d=roll.rects['a']
        event=SimpleNamespace(x=(a+c)/2,y=(b+d)/2)
        roll.press(event); roll.release(event); root.update()
        assert w.selected_note_ids==['a']
        w.problem.set('Synthetic UI verification only')
        w.add_mark(); root.update()
        assert len(w.session.marks['marks'])==1
        w.mark_box.current(0); w.select_mark(); root.update()
        assert w.selected_note_ids==['a']
        # Drag a region containing multiple notes; selection must survive queued Tk events.
        roll.fit(); root.update()
        x,y=roll.xy(.1,66); xx,yy=roll.xy(2.1,58)
        roll.press(SimpleNamespace(x=x,y=y)); roll.release(SimpleNamespace(x=xx,y=yy)); root.update()
        assert set(w.selected_note_ids)=={'a','b'}
        assert w.interval()==w.selected_interval
        before=roll.right-roll.left
        roll.zoom(.5); assert roll.right-roll.left<before
        w.playback_kind='midi'; w.playback_start=1.; w.poll()
        assert roll.cursor==1.5
        w.stop(); assert roll.cursor is None
        # All visible widgets must remain in client bounds at the default size.
        def walk(widget):
            for child in widget.winfo_children():
                yield child
                yield from walk(child)
        for widget in walk(root):
            if widget.winfo_ismapped() and widget.winfo_class() in ('TButton','TLabel','TEntry'):
                assert widget.winfo_rooty()+widget.winfo_height() <= root.winfo_rooty()+root.winfo_height(), str(widget)
        w.full_range(); root.update()
        assert w.selected_note_ids==[] and w.selected_interval==(0.,4.)
    finally:
        w.close()

import pytest
from types import SimpleNamespace
from piano_assistant import review_ui
from piano_assistant.constraints import source_reference
from piano_assistant.review_ui import ReviewWindow, create_root, note_edit_dialog
from tests.test_project_store import inputs, project


class Player:
    device_name='test'
    def stop(self): pass
    def close(self): pass
    def status(self): return {'mode':'playing','position_ms':500}


def test_desktop_confirms_selected_voice_roles_without_changing_notes(project, monkeypatch):
    monkeypatch.setattr(review_ui.messagebox, 'askyesno', lambda *args, **kwargs: True)
    root = create_root()
    w = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        before = [dict(note) for note in w.session.piece['notes']]
        w.roll.select(['a', 'b'], (.25, 2.0))
        w.roll_selected(['a', 'b'], (.25, 2.0))
        w.confirm_role('melody')
        root.update()
        assert w.session.revision == 1
        assert w.session.piece['notes'] == before
        roles = {row['note_id']: row['role'] for row in w.session.piece['annotations']['notes']}
        assert roles == {'a': {'value': 'melody', 'status': 'user_confirmed'},
                         'b': {'value': 'melody', 'status': 'user_confirmed'}}
        assert w.notes.item('a', 'values')[5] == '旋律'
        assert w.notes.item('b', 'values')[5] == '旋律'
        w.confirm_role(None)
        assert all(row['role'] == {'value': None, 'status': 'unknown'}
                   for row in w.session.piece['annotations']['notes'])
        assert w.session.piece['notes'] == before
    finally:
        w.close()


def test_desktop_loads_meter_candidate_and_saves_only_confirmed_grid(project, monkeypatch, tmp_path):
    monkeypatch.setattr(review_ui.messagebox, 'askyesno', lambda *args, **kwargs: True)
    root = create_root()
    w = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        before = [dict(note) for note in w.session.piece['notes']]
        draft = dict(version='1', status='candidate', origin_seconds=.4,
                     tempo_map=[dict(beat=0, bpm=92.5)],
                     meter_map=[dict(bar=1, numerator=3, denominator=4)],
                     pickup_quarters=1)
        payload = dict(decoded=tmp_path/'decoded.wav', result=dict(status='candidate', reasons=[],
            candidates=[dict(id='tracked', metric_analysis=dict(
                preferred_hypothesis_ids=['3-4-phase-1'], hypotheses=[dict(
                    id='3-4-phase-1', meter=dict(numerator=3, denominator=4),
                    downbeat_phase_pulses=1, evidence_score=.42, grid_draft=draft)]))]))
        w._accept_grid_result(payload)
        assert w.grid_numerator.get() == '3' and w.grid_denominator.get() == '4'
        assert float(w.grid_bpm.get()) == pytest.approx(92.5)
        w.save_time_grid()
        assert w.session.revision == 1
        assert w.session.piece['time_grid']['status'] == 'user_confirmed'
        assert w.session.piece['time_grid']['meter_map'][0] == {
            'bar': 1, 'numerator': 3, 'denominator': 4}
        assert w.session.piece['notes'] == before
    finally:
        w.close()


def test_desktop_stages_hesitation_repair_without_saving(project, monkeypatch):
    from piano_assistant import hesitation
    monkeypatch.setattr(review_ui.messagebox, 'askyesno', lambda *args, **kwargs: True)
    root = create_root()
    w = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        w.session.protect(dict(version='1', status='user_confirmed',
            source=source_reference(w.session.piece), mode='Free',
            selection=dict(start=0, end=4), allowed_range=dict(start=0, end=4),
            included_notes=[], locked_note_ids=[], locked_ranges=[]))
        w.refresh_view()
        monkeypatch.setattr(hesitation, 'uniform_ensemble_timing_proposals', lambda _piece: dict(proposals=[
            dict(start_before=.25, start_after=.4, note_ids=['a'])]))
        monkeypatch.setattr(hesitation, 'hesitation_plan', lambda _piece, _rows: dict(operations=[
            dict(op='update', note_id='a', set=dict(start=.4, end=1.15), reason='synthetic')]))
        w.stage_hesitation_correction()
        assert w.session.revision == 1
        assert next(n for n in w.session.piece['notes'] if n['id'] == 'a')['start'] == .25
        assert next(n for n in w.draft_piece['notes'] if n['id'] == 'a')['start'] == .4
        assert w.has_draft()
    finally:
        w.discard_draft(confirm=False)
        w.close()


def test_roll_window_events_save_and_layout(project):
    root=create_root()
    w=ReviewWindow(root,project,player_factory=Player, language='zh')
    try:
        root.update()
        roll=w.roll
        assert any(roll.canvas.type(item) == 'polygon'
                   for item in roll.canvas.find_all())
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


def test_roll_drag_velocity_and_right_click_create_valid_versions(project, monkeypatch):
    monkeypatch.setattr(review_ui.messagebox, 'askyesno', lambda *args, **kwargs: True)
    root = create_root()
    w = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        w.session.protect(dict(version='1', status='user_confirmed',
            source=source_reference(w.session.piece),
            mode='Free', selection=dict(start=0, end=4), allowed_range=dict(start=0, end=4),
            included_notes=[], locked_note_ids=[], locked_ranges=[]))
        w.refresh_view()
        root.update()

        roll = w.roll
        a, b, c, d = roll.rects['a']
        origin = SimpleNamespace(x=(a+c)/2, y=(b+d)/2)
        x0, _y0, x1, _y1 = roll.bounds()
        dx = .5 / (roll.right-roll.left) * (x1-x0)
        row = (_y1-_y0)/(roll.high-roll.low+1)
        target = SimpleNamespace(x=origin.x+dx, y=origin.y-row)
        roll.press(origin)
        roll.motion(target)
        roll.release(target)
        root.update()
        note = next(n for n in w.draft_piece['notes'] if n['id'] == 'a')
        assert note['pitch'] == 61
        assert note['start'] == pytest.approx(.75)
        assert note['end'] == pytest.approx(1.5)

        va, vb, vc, vd = roll.velocity_rects['a']
        click = SimpleNamespace(x=(va+vc)/2, y=(vb+vd)/2)
        unchanged = next(n for n in w.draft_piece['notes'] if n['id'] == 'a')['velocity']
        roll.velocity_press(click)
        roll.velocity_release(click)
        assert next(n for n in w.draft_piece['notes'] if n['id'] == 'a')['velocity'] == unchanged
        height = max(30, roll.velocity.winfo_height()-6)
        velocity_y = height-100/127*(height-7)
        roll.velocity_press(SimpleNamespace(x=(va+vc)/2, y=(vb+vd)/2))
        roll.velocity_motion(SimpleNamespace(x=(va+vc)/2, y=velocity_y))
        roll.velocity_release(SimpleNamespace(x=(va+vc)/2, y=velocity_y))
        root.update()
        note = next(n for n in w.draft_piece['notes'] if n['id'] == 'a')
        assert note['velocity'] == 100

        monkeypatch.setattr(review_ui, 'note_edit_dialog', lambda *_args, **_kwargs: {
            'pitch': 62, 'start': .8, 'end': 1.6, 'velocity': 96})
        a, b, c, d = roll.rects['a']
        roll.context(SimpleNamespace(x=(a+c)/2, y=(b+d)/2))
        root.update()
        note = next(n for n in w.draft_piece['notes'] if n['id'] == 'a')
        assert {key: note[key] for key in ('pitch', 'start', 'end', 'velocity')} == {
            'pitch': 62, 'start': .8, 'end': 1.6, 'velocity': 96}
        assert w.session.revision == 1  # protection only; gestures are still one draft
        operations = w._draft_operations()
        assert len(operations) == 1 and operations[0]['op'] == 'update'
        assert operations[0]['set'] == {'pitch': 62, 'start': .8, 'end': 1.6, 'velocity': 96}
        w.save_draft(confirm=False)
        assert w.session.revision == 2  # protection plus one atomic correction
        note = next(n for n in w.session.piece['notes'] if n['id'] == 'a')
        assert {key: note[key] for key in ('pitch', 'start', 'end', 'velocity')} == {
            'pitch': 62, 'start': .8, 'end': 1.6, 'velocity': 96}
    finally:
        w.close()


def test_exact_note_dialog_returns_validated_fields():
    root = create_root()
    note = dict(id='a', pitch=60, start=.25, end=1., velocity=80)
    try:
        def complete_dialog():
            top = next(child for child in root.winfo_children() if child.winfo_class() == 'Toplevel')
            def walk(widget):
                for child in widget.winfo_children():
                    yield child
                    yield from walk(child)
            widgets = list(walk(top))
            entries = [w for w in widgets if w.winfo_class() == 'TEntry']
            for entry, value in zip(entries, ('62', '.5', '1.5', '100')):
                entry.delete(0, 'end')
                entry.insert(0, value)
            next(w for w in widgets if w.winfo_class() == 'TButton'
                 and w.cget('text') == '加入修改草稿').invoke()
        root.after(50, complete_dialog)
        assert note_edit_dialog(root, note) == {
            'pitch': 62, 'start': .5, 'end': 1.5, 'velocity': 100}
    finally:
        root.destroy()


def test_draft_merges_repeated_edits_and_elides_net_noops(project, monkeypatch):
    root = create_root()
    w = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        w.session.protect(dict(version='1', status='user_confirmed',
            source=source_reference(w.session.piece), mode='Free', selection=dict(start=0, end=4),
            allowed_range=dict(start=0, end=4), included_notes=[], locked_note_ids=[], locked_ranges=[]))
        w.refresh_view(); root.update()
        original = next(n for n in w.draft_base['notes'] if n['id'] == 'a')
        w.roll_edit('a', {'pitch': original['pitch'] + 2}, 'first')
        w.roll_edit('a', {'pitch': original['pitch'] + 4, 'velocity': 91}, 'second')
        operations = w._draft_operations()
        assert len(operations) == 1
        assert operations[0]['set'] == {'pitch': original['pitch'] + 4, 'velocity': 91}
        w.roll_edit('a', {'pitch': original['pitch'], 'velocity': original['velocity']}, 'back')
        assert not w.has_draft()
        assert w.save_draft(confirm=False) is False
        assert w.session.revision == 1

        for field, value in {'pitch': 67, 'start': 2.5, 'end': 3., 'velocity': 70}.items():
            w.fields[field].set(str(value))
        w.correct('add')
        added = next(n['id'] for n in w.draft_piece['notes'] if n['id'].startswith('user-'))
        w.notes.selection_set(added)
        w.selected_note_ids = [added]
        w.correct('delete')
        assert not w.has_draft()
        assert w.session.revision == 1
    finally:
        w.close()


def test_failed_atomic_save_retains_draft_and_discard_restores_base(project, monkeypatch):
    root = create_root()
    w = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        w.session.protect(dict(version='1', status='user_confirmed',
            source=source_reference(w.session.piece), mode='Free', selection=dict(start=0, end=4),
            allowed_range=dict(start=0, end=4), included_notes=[], locked_note_ids=[], locked_ranges=[]))
        w.refresh_view(); root.update()
        original = next(n for n in w.draft_base['notes'] if n['id'] == 'a')['pitch']
        w.roll_edit('a', {'pitch': original + 1}, 'draft failure test')
        monkeypatch.setattr(w.session, 'correct', lambda _ops: (_ for _ in ()).throw(ValueError('synthetic failure')))
        with pytest.raises(ValueError, match='synthetic failure'):
            w.save_draft(confirm=False)
        assert w.has_draft()
        assert next(n for n in w.draft_piece['notes'] if n['id'] == 'a')['pitch'] == original + 1
        assert w.session.revision == 1
        assert w.discard_draft(confirm=False)
        assert not w.has_draft()
        assert next(n for n in w.draft_piece['notes'] if n['id'] == 'a')['pitch'] == original
    finally:
        w.close()


def test_multiple_notes_commit_in_one_correction_version(project):
    root = create_root()
    w = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        w.session.protect(dict(version='1', status='user_confirmed',
            source=source_reference(w.session.piece), mode='Free', selection=dict(start=0, end=4),
            allowed_range=dict(start=0, end=4), included_notes=[], locked_note_ids=[], locked_ranges=[]))
        w.refresh_view(); root.update()
        a = next(n for n in w.draft_piece['notes'] if n['id'] == 'a')
        b = next(n for n in w.draft_piece['notes'] if n['id'] == 'b')
        w.roll_edit('a', {'pitch': a['pitch'] + 1}, 'first note')
        w.roll_edit('b', {'velocity': b['velocity'] + 1}, 'second note')
        assert len(w._draft_operations()) == 2
        previous = w.session.piece['version_id']
        w.save_draft(confirm=False)
        assert w.session.revision == 2
        assert w.session.piece['parent_version'] == previous
        assert len(w.session.piece['correction']['plan']['operations']) == 2
        assert {op['note_id'] for op in w.session.piece['correction']['plan']['operations']} == {'a', 'b'}
    finally:
        w.close()

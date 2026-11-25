"""Independent piano notation for a committed Qt workspace draft."""
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import json
from tempfile import TemporaryDirectory
import subprocess
import xml.etree.ElementTree as ET

import soundfile as sf

from .climax_midi import atomic_create
from .local_notation import issue as local_issue
from .local_score import local_xml
from .musicxml_io import NotationGridError, export_musicxml
from .score_view import MUSESCORE, render_musicxml, run_process
from .time_grid import TimeGrid


def score_requirement(piece):
    if not piece:
        return '请先打开工程。'
    if not piece['notes']:
        return '当前草稿没有音符。'
    grid = piece.get('time_grid', {})
    confirmed = grid.get('status') == 'user_confirmed'
    missing = []
    if not confirmed or not grid.get('meter_map'):
        missing.append('全曲拍号')
    if not confirmed or not grid.get('tempo_map'):
        missing.append('拍点与速度网格')
    hands = {entry['note_id'] for entry in piece.get('annotations', {}).get('notes', [])
             if entry['hand']['status'] == 'user_confirmed' and entry['hand']['value'] in ('left', 'right')}
    if any(note['id'] not in hands for note in piece['notes']):
        missing.append('逐音手别')
    if piece.get('notation_voices', {}).get('status') != 'user_confirmed':
        missing.append('声部分配')
    return '待确认：' + '、'.join(missing) if missing else ''


def align_for_notation(piece):
    clock = TimeGrid(piece['time_grid'])
    largest = 0.
    for note in piece['notes']:
        for key in ('start', 'end'):
            before = note[key]
            beat = clock.seconds_to_beat(before)
            note[key] = clock.beat_to_seconds(round(beat * 4) / 4)
            largest = max(largest, abs(note[key] - before))
        if note['end'] <= note['start']:
            raise ValueError('对齐后音符时值为零，请核对 ' + note['id'])
        piece['duration_seconds'] = max(piece['duration_seconds'], note['end'])
    return largest


@dataclass
class DraftScore:
    version: str
    xml: bytes
    pages: list
    alignment: str
    folder: TemporaryDirectory
    original_xml: bytes
    offset: int = 0
    draft: bool = False

    def shifted(self, offset):
        xml = transpose_score_xml(self.original_xml, offset)
        folder = TemporaryDirectory(prefix='score-', dir=Path(self.folder.name).parent)
        try:
            path = Path(folder.name) / 'score.musicxml'
            path.write_bytes(xml)
            from .duet_notation import PREFIX
            pages = (_render_preview(path, self.alignment, self.draft)
                     if self.alignment.startswith(PREFIX) else render_musicxml(path, dpi=180))
            return DraftScore(self.version, xml, pages, self.alignment, folder,
                              self.original_xml, offset, self.draft)
        except Exception:
            folder.cleanup()
            raise

    def audition(self):
        folder = Path(self.folder.name)
        wav = folder / 'audition.wav'
        if not wav.exists():
            pending = folder / 'rendering.wav'
            run_process([MUSESCORE, '-o', pending, folder / 'score.musicxml'], timeout=120)
            if sf.info(pending).frames == 0:
                raise ValueError('谱面试听未生成有效音频。')
            pending.replace(wav)
        return wav, sf.info(wav).duration

    def export(self, path, *, allow_draft=False):
        if self.draft and not allow_draft:
            raise ValueError("当前为全曲草稿，请使用草稿导出。")
        path = Path(path)
        if path.suffix.lower() != '.musicxml':
            raise ValueError('请选择 .musicxml 文件。')
        if path.exists():
            raise FileExistsError('同名文件已存在，请选择新文件名。')
        atomic_create(path, self.xml, windows_rename=True)
        return path


NATURALS = dict(zip('CDEFGAB', (0, 2, 4, 5, 7, 9, 11)))


def transpose_score_xml(original, offset):
    if offset == 0:
        return original
    root = ET.fromstring(original)
    for part in root.findall('part'):
        signatures = {}
        for measure in part.findall('measure'):
            for key in measure.findall('attributes/key'):
                fifths = key.find('fifths')
                if fifths is None or key.find('cancel') is not None:
                    raise ValueError('当前调号格式暂不支持移调。')
                prior = int(fifths.text)
                candidates = [i for i in range(-7, 8) if (7*(i-prior)-offset) % 12 == 0]
                target = min(candidates, key=lambda i: (abs(i), abs(i-prior), -i*offset))
                if offset % 12 == 0:
                    target = prior
                fifths.text = str(target)
                if key.get('number') is None:
                    signatures.clear()
                signatures[key.get('number')] = target
            for note in measure.findall('note[pitch]'):
                pitch = note.find('pitch')
                midi = ((int(pitch.findtext('octave'))+1)*12 + NATURALS[pitch.findtext('step')]
                        + int(pitch.findtext('alter', '0')) + offset)
                if not 21 <= midi <= 108:
                    raise ValueError(f'移调后音高 {midi} 超出钢琴音域 A0–C8（21–108）。')
                fifths = signatures.get(note.findtext('staff'), signatures.get(None, 0))
                order = 'FCGDAEB' if fifths > 0 else 'BEADGCF'
                sign = 1 if fifths > 0 else -1
                choices = []
                for step, natural in NATURALS.items():
                    alter = (midi-natural+6) % 12 - 6
                    if abs(alter) <= 1:
                        expected = sign if step in order[:abs(fifths)] else 0
                        prefer_sharp = fifths > 0 or (not fifths and offset > 0)
                        rank = (abs(alter-expected), abs(alter), alter < 0 if prefer_sharp else alter > 0)
                        choices.append((rank, step, natural, alter))
                _, step, natural, alter = min(choices)
                pitch.clear()
                ET.SubElement(pitch, 'step').text = step
                if alter:
                    ET.SubElement(pitch, 'alter').text = str(alter)
                ET.SubElement(pitch, 'octave').text = str((midi-natural-alter)//12-1)
                accidental = note.find('accidental')
                if accidental is not None:
                    note.remove(accidental)
    ET.indent(root, space='  ')
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def generate_score(draft, temp_root, review=None):
    issue = local_issue(draft, review) if review is not None else score_requirement(draft)
    if issue:
        raise ValueError(issue)
    piece = deepcopy(draft)
    piece['pedals'] = []  # The notation layer has no pedal lines.
    folder = TemporaryDirectory(prefix='score-', dir=temp_root)
    path = Path(folder.name) / 'score.musicxml'
    try:
        alignment = '沿用已确认网格，未移动音符'
        if review is not None:
            alignment = local_xml(piece, review, path)
        else:
            try:
                export_musicxml(piece, path)
            except NotationGridError:
                largest = align_for_notation(piece)
                export_musicxml(piece, path)
                alignment = f'谱面对齐至十六分音符，最大移动 {largest * 1000:.1f} 毫秒'
        # Only an explicitly confirmed signature belongs in the notation snapshot.
        signatures = [(review or {}).get('key_signature'), piece.get('key_signature')]
        signature = next((s for s in signatures if isinstance(s, dict)
                          and s.get('status') == 'user_confirmed'), None)
        if signature is not None:
            fifths = signature.get('fifths')
            if type(fifths) is not int or not -7 <= fifths <= 7:
                raise ValueError('已确认调号缺少有效的升降号数量。')
            tree = ET.parse(path)
            for attributes in tree.findall('part/measure[1]/attributes'):
                key = ET.Element('key')
                ET.SubElement(key, 'fifths').text = str(fifths)
                if signature.get('mode'):
                    ET.SubElement(key, 'mode').text = signature['mode']
                attributes.insert(1, key)
            ET.indent(tree, space='  ')
            tree.write(path, encoding='utf-8', xml_declaration=True)
        pages = render_musicxml(path, dpi=180)
        xml = path.read_bytes()
        return DraftScore(draft['version_id'], xml, pages, alignment, folder, xml)
    except Exception:
        folder.cleanup()
        raise


def _render_preview(path, alignment, draft):
    from . import duet_notation
    if alignment.startswith(duet_notation.PREFIX):
        try:
            return duet_notation.render_preview(path)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass  # Keep the existing local renderer as a secondary option.
    try:
        return render_musicxml(path, dpi=180)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        if not draft:
            raise
        return []


def generate_full_score(piece, sections, temp_root, draft, *, prefer_duet=False):
    from .full_score_review import write_score
    folder = TemporaryDirectory(prefix='score-', dir=temp_root)
    try:
        path = Path(folder.name) / 'score.musicxml'
        from . import duet_notation
        alignment = None
        prefix = ''
        if draft and prefer_duet and duet_notation.eligible(piece, sections):
            try:
                alignment = write_duet_draft(piece, path)
            except (OSError, ValueError, KeyError, RuntimeError, ET.ParseError, TimeoutError, subprocess.SubprocessError) as e:
                (Path(folder.name) / 'duet-error.txt').write_text(type(e).__name__, encoding='utf8')
                prefix = duet_notation.FALLBACK
        if alignment is None:
            alignment = prefix + write_score(piece, sections, path, draft)
        pages = _render_preview(path, alignment, draft)
        xml = path.read_bytes()
        return DraftScore(piece['version_id'], xml, pages, alignment, folder, xml, draft=draft)
    except Exception:
        folder.cleanup()
        raise


def write_duet_draft(piece, path):
    """Same vetted solo-piano engine for original and isolated keyboard drafts."""
    from . import duet_notation
    duet_xml = duet_notation.make_score(piece, path.parent)
    path.write_bytes(duet_xml.read_bytes())
    duet_label = duet_notation.PREFIX + '自动制谱，拍号、时值与声部待核对。'
    check = json.loads((path.parent / 'duet-attack-review.json').read_text(encoding='utf-8'))
    missing = sum(check['missing_by_pitch'].values())
    extra = sum(check['extra_by_pitch'].values())
    if missing or extra:
        difference = '、'.join([part for count, part in
            ((missing, f'少 {missing} 次'), (extra, f'多 {extra} 次')) if count])
        duet_label += f"谱面起音 {check['score']}/{check['original']}（{difference}），待核对。"
    return duet_label + '演奏 MIDI 未改动。'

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
from .windows_data import portable
from .score_view import MUSESCORE, render_musicxml, run_process
from .time_grid import TimeGrid


# Score requirement.
def score_requirement(piece):
    # Exit early when no piece.
    if not piece:
        return '请先打开工程。'
    # Exit early when not piece['notes'].
    if not piece['notes']:
        return '当前草稿没有音符。'
    # Look up 'time_grid' on piece for grid.
    grid = piece.get('time_grid', {})
    confirmed = grid.get('status') == 'user_confirmed'
    missing = []
    # Handle the case where not confirmed or not grid.get('meter_map').
    if not confirmed or not grid.get('meter_map'):
        missing.append('全曲拍号')
    # Handle the case where not confirmed or not grid.get('tempo_map').
    if not confirmed or not grid.get('tempo_map'):
        missing.append('拍点与速度网格')
    # Deduplicate entries for hands.
    hands = {entry['note_id'] for entry in piece.get('annotations', {}).get('notes', [])
             if entry['hand']['status'] == 'user_confirmed' and entry['hand']['value'] in ('left', 'right')}
    # Handle the case where any((note['id'] not in hands for note in piece['notes'])).
    if any(note['id'] not in hands for note in piece['notes']):
        missing.append('逐音手别')
    if piece.get('notation_voices', {}).get('status') != 'user_confirmed':
        missing.append('声部分配')
    return '待确认：' + '、'.join(missing) if missing else ''


# Align for notation.
def align_for_notation(piece):
    # Use time grid to compute clock.
    clock = TimeGrid(piece['time_grid'])
    largest = 0.
    # Process note from piece['notes'].
    for note in piece['notes']:
        # Process key from ('start', 'end').
        for key in ('start', 'end'):
            before = note[key]
            # Use seconds to beat on clock to compute beat.
            beat = clock.seconds_to_beat(before)
            # Use beat to seconds on clock to compute note[key].
            note[key] = clock.beat_to_seconds(round(beat * 4) / 4)
            # Take the largest value for largest.
            largest = max(largest, abs(note[key] - before))
        # Reject this input when note['end'] <= note['start'].
        if note['end'] <= note['start']:
            raise ValueError('对齐后音符时值为零，请核对 ' + note['id'])
        # Take the largest value for piece['duration_seconds'].
        piece['duration_seconds'] = max(piece['duration_seconds'], note['end'])
    return largest


# Keep draft score fields together as one record.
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
        # Use transpose score xml to compute xml.
        xml = transpose_score_xml(self.original_xml, offset)
        # Use temporary directory to compute folder.
        folder = TemporaryDirectory(prefix='score-', dir=Path(self.folder.name).parent)
        try:
            # Divide to calculate path.
            path = Path(folder.name) / 'score.musicxml'
            # Write bytes on path.
            path.write_bytes(xml)
            # Render the transposed MusicXML through the same preview path as the original.
            pages = _render_preview(path, self.alignment, self.draft)
            return DraftScore(self.version, xml, pages, self.alignment, folder,
                              self.original_xml, offset, self.draft)
        except Exception:
            # Cleanup on folder.
            folder.cleanup()
            raise

    def audition(self):
        # Use path to compute folder.
        folder = Path(self.folder.name)
        # Divide to calculate wav.
        wav = folder / 'audition.wav'
        # Handle the case where not wav.exists().
        if not wav.exists():
            # Score audio synthesis is separate from PNG preview and MusicXML.
            if not MUSESCORE.is_file():
                raise ValueError('Score audio requires MuseScore 3. You can still preview and export MusicXML.')
            pending = folder / 'rendering.wav'
            # Run process.
            run_process([MUSESCORE, '-o', pending, folder / 'score.musicxml'], timeout=120)
            # Reject this input when sf.info(pending).frames == 0.
            if sf.info(pending).frames == 0:
                raise ValueError('谱面试听未生成有效音频。')
            # Replace on pending.
            pending.replace(wav)
        return wav, sf.info(wav).duration

    # Export.
    def export(self, path, *, allow_draft=False):
        # Reject this input when self.draft and (not allow_draft).
        if self.draft and not allow_draft:
            raise ValueError("当前为全曲草稿，请使用草稿导出。")
        # Use path to compute path.
        path = Path(path)
        # Reject this input when path.suffix.lower() != '.musicxml'.
        if path.suffix.lower() != '.musicxml':
            raise ValueError('请选择 .musicxml 文件。')
        # Reject this input when path.exists().
        if path.exists():
            raise FileExistsError('同名文件已存在，请选择新文件名。')
        # Atomic create.
        atomic_create(path, self.xml, windows_rename=True)
        return path


# Snapshot naturals as a dict.
NATURALS = dict(zip('CDEFGAB', (0, 2, 4, 5, 7, 9, 11)))


def transpose_score_xml(original, offset):
    # Exit early when offset == 0.
    if offset == 0:
        return original
    # Use fromstring on et to compute root.
    root = ET.fromstring(original)
    # Process part from root.findall('part').
    for part in root.findall('part'):
        signatures = {}
        # Process measure from part.findall('measure').
        for measure in part.findall('measure'):
            # Process key from measure.findall('attributes/key').
            for key in measure.findall('attributes/key'):
                # Look up 'fifths' on key for fifths.
                fifths = key.find('fifths')
                # Reject this input when fifths is None or key.find('cancel') is not None.
                if fifths is None or key.find('cancel') is not None:
                    raise ValueError('当前调号格式暂不支持移调。')
                # Normalize prior to an integer.
                prior = int(fifths.text)
                # Collect the selected entries as candidates.
                candidates = [i for i in range(-7, 8) if (7*(i-prior)-offset) % 12 == 0]
                # Take the smallest value for target.
                target = min(candidates, key=lambda i: (abs(i), abs(i-prior), -i*offset))
                # Handle the case where offset % 12 == 0.
                if offset % 12 == 0:
                    target = prior
                # Normalize text to text.
                fifths.text = str(target)
                # Handle a missing key.get('number').
                if key.get('number') is None:
                    # Clear on signatures.
                    signatures.clear()
                signatures[key.get('number')] = target
            # Process note from measure.findall('note[pitch]').
            for note in measure.findall('note[pitch]'):
                # Look up 'pitch' on note for pitch.
                pitch = note.find('pitch')
                # Combine the values for midi.
                midi = ((int(pitch.findtext('octave'))+1)*12 + NATURALS[pitch.findtext('step')]
                        + int(pitch.findtext('alter', '0')) + offset)
                # Reject this input when not 21 <= midi <= 108.
                if not 21 <= midi <= 108:
                    raise ValueError(f'移调后音高 {midi} 超出钢琴音域 A0–C8（21–108）。')
                # Look up note.findtext('staff') on signatures for fifths.
                fifths = signatures.get(note.findtext('staff'), signatures.get(None, 0))
                # Choose order based on fifths > 0.
                order = 'FCGDAEB' if fifths > 0 else 'BEADGCF'
                # Choose sign based on fifths > 0.
                sign = 1 if fifths > 0 else -1
                # Start an empty list for choices.
                choices = []
                # Process step, natural from NATURALS.items().
                for step, natural in NATURALS.items():
                    # Subtract to find alter.
                    alter = (midi-natural+6) % 12 - 6
                    # Handle the case where abs(alter) <= 1.
                    if abs(alter) <= 1:
                        # Choose expected based on step in order[:abs(fifths)].
                        expected = sign if step in order[:abs(fifths)] else 0
                        prefer_sharp = fifths > 0 or (not fifths and offset > 0)
                        rank = (abs(alter-expected), abs(alter), alter < 0 if prefer_sharp else alter > 0)
                        # Collect rank, step, natural, alter in choices.
                        choices.append((rank, step, natural, alter))
                # Take the smallest value for , step, natural, alter.
                _, step, natural, alter = min(choices)
                # Clear on pitch.
                pitch.clear()
                ET.SubElement(pitch, 'step').text = step
                # Handle the case where alter.
                if alter:
                    # Normalize text to text.
                    ET.SubElement(pitch, 'alter').text = str(alter)
                # Normalize text to text.
                ET.SubElement(pitch, 'octave').text = str((midi-natural-alter)//12-1)
                # Look up 'accidental' on note for accidental.
                accidental = note.find('accidental')
                # Use the available accidental.
                if accidental is not None:
                    # Remove on note.
                    note.remove(accidental)
    # Indent on et.
    ET.indent(root, space='  ')
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


# Generate score.
def generate_score(draft, temp_root, review=None):
    # Choose issue based on review is not None.
    issue = local_issue(draft, review) if review is not None else score_requirement(draft)
    # Reject this input when issue.
    if issue:
        raise ValueError(issue)
    # Use deepcopy to compute piece.
    piece = deepcopy(draft)
    piece['pedals'] = []  # The notation layer has no pedal lines.
    folder = TemporaryDirectory(prefix='score-', dir=temp_root)
    # Divide to calculate path.
    path = Path(folder.name) / 'score.musicxml'
    try:
        alignment = '沿用已确认网格，未移动音符'
        # Use the available review.
        if review is not None:
            # Use local xml to compute alignment.
            alignment = local_xml(piece, review, path)
        else:
            try:
                # Export musicxml.
                export_musicxml(piece, path)
            except NotationGridError:
                # Use align for notation to compute largest.
                largest = align_for_notation(piece)
                # Export musicxml.
                export_musicxml(piece, path)
                # Format alignment using the current values.
                alignment = f'谱面对齐至十六分音符，最大移动 {largest * 1000:.1f} 毫秒'
        # Only an explicitly confirmed signature belongs in the notation snapshot.
        signatures = [(review or {}).get('key_signature'), piece.get('key_signature')]
        # Use next to compute signature.
        signature = next((s for s in signatures if isinstance(s, dict)
                          and s.get('status') == 'user_confirmed'), None)
        # Use the available signature.
        if signature is not None:
            # Look up 'fifths' on signature for fifths.
            fifths = signature.get('fifths')
            # Reject this input when type(fifths) is not int or not -7 <= fifths <= 7.
            if type(fifths) is not int or not -7 <= fifths <= 7:
                raise ValueError('已确认调号缺少有效的升降号数量。')
            # Use parse on et to compute tree.
            tree = ET.parse(path)
            # Process attributes from tree.findall('part/measure[1]/attributes').
            for attributes in tree.findall('part/measure[1]/attributes'):
                # Use element on et to compute key.
                key = ET.Element('key')
                # Normalize text to text.
                ET.SubElement(key, 'fifths').text = str(fifths)
                # Handle the case where signature.get('mode').
                if signature.get('mode'):
                    ET.SubElement(key, 'mode').text = signature['mode']
                # Insert on attributes.
                attributes.insert(1, key)
            # Indent on et.
            ET.indent(tree, space='  ')
            # Write on tree.
            tree.write(path, encoding='utf-8', xml_declaration=True)
        # Use render musicxml to compute pages.
        pages = _render_preview(path, alignment, False)
        # Use read bytes on path to compute xml.
        xml = path.read_bytes()
        return DraftScore(draft['version_id'], xml, pages, alignment, folder, xml)
    except Exception:
        # Cleanup on folder.
        folder.cleanup()
        raise


# Render preview.
def _render_preview(path, alignment, draft):
    from . import duet_notation
    # Handle the case where alignment.startswith(duet_notation.PREFIX).
    if alignment.startswith(duet_notation.PREFIX) and not portable():
        try:
            return duet_notation.render_preview(path)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass  # Keep the existing local renderer as a secondary option.
    try:
        return render_musicxml(path, dpi=180)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        # Keep the generated MusicXML exportable even when no image renderer is available.
        return []


# Generate full score.
def generate_full_score(piece, sections, temp_root, draft, *, prefer_duet=False):
    from .full_score_review import write_score
    # Use temporary directory to compute folder.
    folder = TemporaryDirectory(prefix='score-', dir=temp_root)
    try:
        # Divide to calculate path.
        path = Path(folder.name) / 'score.musicxml'
        from . import duet_notation
        alignment = None
        prefix = ''
        if draft and prefer_duet and duet_notation.eligible(piece, sections):
            try:
                # Use write duet draft to compute alignment.
                alignment = write_duet_draft(piece, path)
            except (OSError, ValueError, KeyError, RuntimeError, ET.ParseError, TimeoutError, subprocess.SubprocessError) as e:
                # Write text.
                (Path(folder.name) / 'duet-error.txt').write_text(type(e).__name__, encoding='utf8')
                if portable():
                    raise RuntimeError(f'DuET score generation failed: {e}') from e
                prefix = duet_notation.FALLBACK
        # Handle a missing alignment.
        if alignment is None:
            # Combine the values for alignment.
            alignment = prefix + write_score(piece, sections, path, draft)
        # Use render preview to compute pages.
        pages = _render_preview(path, alignment, draft)
        # Use read bytes on path to compute xml.
        xml = path.read_bytes()
        return DraftScore(piece['version_id'], xml, pages, alignment, folder, xml, draft=draft)
    except Exception:
        # Cleanup on folder.
        folder.cleanup()
        raise


# Write duet draft.
def write_duet_draft(piece, path):
    """Same vetted solo-piano engine for original and isolated keyboard drafts."""
    from . import duet_notation
    # Use make score on duet notation to compute duet xml.
    duet_xml = duet_notation.make_score(piece, path.parent)
    # Write bytes on path.
    path.write_bytes(duet_xml.read_bytes())
    # Combine the values for duet label.
    duet_label = duet_notation.PREFIX + '自动制谱，拍号、时值与声部待核对。'
    # Use loads on json to compute check.
    check = json.loads((path.parent / 'duet-attack-review.json').read_text(encoding='utf-8'))
    # Total the values for missing.
    missing = sum(check['missing_by_pitch'].values())
    # Total the values for extra.
    extra = sum(check['extra_by_pitch'].values())
    # Handle the case where missing or extra.
    if missing or extra:
        difference = '、'.join([part for count, part in
            ((missing, f'少 {missing} 次'), (extra, f'多 {extra} 次')) if count])
        duet_label += f"谱面起音 {check['score']}/{check['original']}（{difference}），待核对。"
    return duet_label + '演奏 MIDI 未改动。'

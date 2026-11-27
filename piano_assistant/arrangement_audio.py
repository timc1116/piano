"""Independent, manually imported mixes stored inside a workspace snapshot."""
from hashlib import sha256
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from .playback import decode_recording
from .project_store import _connection
from .suno_local import audio_info


def interval(start, end, duration):
    # Reject this input when not 0 <= start < end <= duration.
    if not 0 <= start < end <= duration:
        raise ValueError(f'起止点须在 0 至 {duration:.3f} 秒内，且结束晚于开始')
    return start, end


# Decode.
def _decode(audio):
    # Use path to compute source.
    source = Path(audio)
    # Reject this input when source.suffix.lower() not in ('.wav', '.mp3', '.m4a', '.flac').
    if source.suffix.lower() not in ('.wav', '.mp3', '.m4a', '.flac'):
        raise ValueError('请选择 WAV、MP3、M4A 或 FLAC 音频')
    # Keep temporary directory scoped to this block.
    with TemporaryDirectory() as folder:
        # Divide to calculate wav.
        wav = Path(folder) / 'mix.wav'
        # Decode recording.
        decode_recording(source, wav)
        duration = audio_info(wav)['duration']
        # Use read bytes on wav to compute pcm.
        pcm = wav.read_bytes()
    return sha256(pcm).hexdigest(), pcm, duration


# Ensure mixes.
def _ensure_mixes(db):
    # Execute on db.
    db.execute("""CREATE TABLE IF NOT EXISTS imported_mixes (
        id TEXT PRIMARY KEY, label TEXT NOT NULL, wav BLOB NOT NULL,
        original_start REAL, original_end REAL, mix_start REAL, mix_end REAL,
        adopted INTEGER NOT NULL CHECK(adopted IN (0,1)))""")


# Insert.
def _insert(db, decoded, label, original_duration):
    ident, pcm, duration = decoded
    # Execute on db.
    db.execute('INSERT INTO imported_mixes VALUES (?,?,?,?,?,?,?,0)',
               (ident, label, pcm, 0, original_duration, 0, duration))


def add(path, audio, original_duration, *, label=None):
    # Use decode to compute decoded.
    decoded = _decode(audio)
    # Keep connection scoped to this block.
    with _connection(path, write=True) as db:
        # Ensure mixes.
        _ensure_mixes(db)
        if db.execute('SELECT 1 FROM imported_mixes WHERE id=?', (decoded[0],)).fetchone():
            raise ValueError('该音频已在候选中')
        # Insert.
        _insert(db, decoded, label or Path(audio).stem, original_duration)
    return decoded[0]


# Use compile on re to compute revision label.
_REVISION_LABEL = re.compile(r'(?:修改版\s*|Cover\s+|.*-suno-api\.io-)([1-9][0-9]{0,8})')


def add_cover_batch(path, candidates, original_duration):
    """Append receipt-ordered local audio. Preserve old titles and project-scoped numbering."""
    # Keep connection scoped to this block.
    with _connection(path, write=True) as db:
        # Ensure mixes.
        _ensure_mixes(db)
        # Execute on db.
        db.execute('CREATE TABLE IF NOT EXISTS cover_provider_candidates '
                   '(audio_id TEXT PRIMARY KEY,song_id TEXT NOT NULL)')
        # Execute on db.
        db.execute('CREATE TABLE IF NOT EXISTS cover_candidate_versions '
                   '(audio_id TEXT PRIMARY KEY REFERENCES imported_mixes(id), version_no INTEGER UNIQUE NOT NULL)')
        # Collect the selected entries as labels.
        labels = [row[0] for row in db.execute('SELECT label FROM imported_mixes')]
        # Index the selected entries as linked.
        linked = {song: audio for audio, song in db.execute(
            'SELECT audio_id,song_id FROM cover_provider_candidates JOIN imported_mixes ON audio_id=id')}
        # Take the largest value for top.
        top = max(
            len(linked),
            db.execute('SELECT COALESCE(MAX(version_no),0) FROM cover_candidate_versions').fetchone()[0],
            max((int(match[1]) for label in labels if (match := _REVISION_LABEL.fullmatch(label))), default=0))
        result = []
        # Process song, source from candidates.
        for song, source in candidates:
            # Handle the case where song in linked.
            if song in linked:
                # Collect linked[song] in result.
                result.append(linked[song])
                continue
            # Use decode to compute decoded.
            decoded = _decode(source)
            ident = decoded[0]
            if db.execute('SELECT 1 FROM imported_mixes WHERE id=?', (ident,)).fetchone():
                raise ValueError('该音频已在候选中，保留原候选名称及来源')
            top += 1
            # Insert.
            _insert(db, decoded, f'修改版 {top}', original_duration)
            # Execute on db.
            db.execute('INSERT INTO cover_provider_candidates VALUES (?,?)', (ident, song))
            # Execute on db.
            db.execute('INSERT INTO cover_candidate_versions VALUES (?,?)', (ident, top))
            linked[song] = ident
            # Collect ident in result.
            result.append(ident)
    return result


# Read.
def read(db, folder, original_duration):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='imported_mixes'").fetchone():
        return []
    rows = []
    # Process each ident, label, pcm, a, b, c, d, adopted.
    for ident, label, pcm, a, b, c, d, adopted in db.execute('SELECT * FROM imported_mixes ORDER BY rowid'):
        # Reject this input when sha256(pcm).hexdigest() != ident.
        if sha256(pcm).hexdigest() != ident:
            raise ValueError('导入编配音频校验失败')
        # Divide to calculate wav.
        wav = Path(folder) / (ident + '.wav')
        # Write bytes on wav.
        wav.write_bytes(pcm)
        # Read duration from audio_info(wav)['duration'].
        duration = audio_info(wav)['duration']
        # Interval.
        interval(a, b, original_duration)
        # Interval.
        interval(c, d, duration)
        # Collect this entry in rows.
        rows.append(dict(id=ident, label=label, path=str(wav), duration=duration,
                         originalStart=a, originalEnd=b, mixStart=c, mixEnd=d, adopted=bool(adopted)))
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cover_provider_candidates'").fetchone():
        # Snapshot ids as a dict.
        ids=dict(db.execute('SELECT audio_id, song_id FROM cover_provider_candidates'))
        # Process row from rows.
        for row in rows:
            # Handle the case where row['id'] in ids.
            if row['id'] in ids:
                row['songId']=ids[row['id']]
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cover_candidate_versions'").fetchone():
        # Snapshot versions as a dict.
        versions = dict(db.execute('SELECT audio_id, version_no FROM cover_candidate_versions'))
        # Process row from rows.
        for row in rows:
            # Handle the case where row['id'] in versions.
            if row['id'] in versions:
                row['coverVersion'] = versions[row['id']]
    return rows


# Update.
def update(path, ident, action, original_range, mix_range):
    # Keep connection scoped to this block.
    with _connection(path, write=True) as db:
        if not db.execute('SELECT 1 FROM imported_mixes WHERE id=?', (ident,)).fetchone():
            raise ValueError('编配候选已过期')
        # Handle the case where action == 'restore'.
        if action == 'restore':
            # Execute on db.
            db.execute('UPDATE imported_mixes SET adopted=0')
            return
        # Reject this input when action not in ('adopt', 'marks').
        if action not in ('adopt', 'marks'):
            raise ValueError('未知的编配操作')
        # Execute on db.
        db.execute('UPDATE imported_mixes SET original_start=?,original_end=?,mix_start=?,mix_end=? WHERE id=?',
                   (*original_range, *mix_range, ident))
        # Handle the case where action == 'adopt'.
        if action == 'adopt':
            # Execute on db.
            db.execute('UPDATE imported_mixes SET adopted=(id=?)', (ident,))

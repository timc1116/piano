"""Local recent projects. Only successful model transactions publish entries."""
import json
from datetime import datetime
from pathlib import Path

from .windows_data import workspace_settings
from PySide6.QtCore import QLockFile, QSettings, QStandardPaths


def display_title(model, path):
    # Exit early when model.duet and model.duet.get('title').
    if model.duet and model.duet.get('title'):
        return model.duet['title'] + ' 双轨'
    title = model.piece.get('title') or model.piece.get('metadata', {}).get('title')
    # Use next to compute adopted.
    adopted = next((r['label'] for r in model.mixes if r['adopted']), '')
    return ' · '.join(filter(None, (title, adopted))) or Path(path).stem


# Group the state and operations for project library.
class ProjectLibrary:
    # Set up the project library state and dependencies.
    def __init__(self):
        # Use qsettings to compute settings.
        self.settings = workspace_settings('PianoWorkspace', 'Piano')

    def entries(self):
        # Sync on settings.
        self.settings.sync()
        try:
            # Use loads on json to compute rows.
            rows = json.loads(self.settings.value('library/recent', '[]'))
        except (TypeError, ValueError):
            return []
        # Exit early when not isinstance(rows, list).
        if not isinstance(rows, list):
            return []
        # Collect the selected entries as rows.
        rows = [r for r in rows if isinstance(r, dict) and
                all(isinstance(r.get(k), str) for k in ('path', 'time', 'title'))]
        return [dict(row, folder=str(Path(row['path']).parent), available=Path(row['path']).is_file()) for row in rows]

    # Update.
    def update(self, remove, new=None):
        # Divide to calculate directory.
        directory = Path(QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)) / 'PianoWorkspace'
        # Mkdir on directory.
        directory.mkdir(parents=True, exist_ok=True)
        # Use qlock file to compute lock.
        lock = QLockFile(str(directory / 'recent-projects.lock'))
        # Reject this input when not lock.tryLock(1000).
        if not lock.tryLock(1000):
            raise OSError('其他窗口正在更新项目库，请稍后重试。')
        try:
            # Deduplicate entries for paths.
            paths = {Path(p) for p in remove if p}
            # Collect the selected entries as rows.
            rows = [dict(path=r['path'], title=r['title'], time=r['time'])
                    for r in self.entries() if Path(r['path']) not in paths]
            # Set value on settings.
            self.settings.setValue('library/recent', json.dumps(([new] if new else []) + rows, ensure_ascii=False))
            # Sync on settings.
            self.settings.sync()
            # Reject this input when self.settings.status() != QSettings.NoError.
            if self.settings.status() != QSettings.NoError:
                raise OSError('无法保存本机最近项目设置。')
        finally:
            # Unlock on lock.
            lock.unlock()

    def remember(self, model, path, previous=''):
        # Normalize path to text.
        path = str(Path(path).resolve())
        # Merge these entries into self.
        self.update([path, previous], dict(path=path, title=display_title(model, path),
                                          time=datetime.now().astimezone().isoformat(timespec='seconds')))

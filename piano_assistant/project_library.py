"""Local recent projects. Only successful model transactions publish entries."""
import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QLockFile, QSettings, QStandardPaths


def display_title(model, path):
    if model.duet and model.duet.get('title'):
        return model.duet['title'] + ' 双轨'
    title = model.piece.get('title') or model.piece.get('metadata', {}).get('title')
    adopted = next((r['label'] for r in model.mixes if r['adopted']), '')
    return ' · '.join(filter(None, (title, adopted))) or Path(path).stem


class ProjectLibrary:
    def __init__(self):
        self.settings = QSettings('PianoWorkspace', 'Piano')

    def entries(self):
        self.settings.sync()
        try:
            rows = json.loads(self.settings.value('library/recent', '[]'))
        except (TypeError, ValueError):
            return []
        if not isinstance(rows, list):
            return []
        rows = [r for r in rows if isinstance(r, dict) and
                all(isinstance(r.get(k), str) for k in ('path', 'time', 'title'))]
        return [dict(row, folder=str(Path(row['path']).parent), available=Path(row['path']).is_file()) for row in rows]

    def update(self, remove, new=None):
        directory = Path(QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)) / 'PianoWorkspace'
        directory.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(directory / 'recent-projects.lock'))
        if not lock.tryLock(1000):
            raise OSError('其他窗口正在更新项目库，请稍后重试。')
        try:
            paths = {Path(p) for p in remove if p}
            rows = [dict(path=r['path'], title=r['title'], time=r['time'])
                    for r in self.entries() if Path(r['path']) not in paths]
            self.settings.setValue('library/recent', json.dumps(([new] if new else []) + rows, ensure_ascii=False))
            self.settings.sync()
            if self.settings.status() != QSettings.NoError:
                raise OSError('无法保存本机最近项目设置。')
        finally:
            lock.unlock()

    def remember(self, model, path, previous=''):
        path = str(Path(path).resolve())
        self.update([path, previous], dict(path=path, title=display_title(model, path),
                                          time=datetime.now().astimezone().isoformat(timespec='seconds')))

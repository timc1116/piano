"""Inspect actual Windows MCI progress without changing the project."""
from pathlib import Path
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from piano_assistant.playback import WindowsPlayer
from piano_assistant.project_store import read_version

piece = read_version(sys.argv[1])
player = WindowsPlayer()
try:
    player.play_piece(piece, 0, 4)
    print('device', player.device_name, 'length', player.command('status %s length' % player.alias), flush=True)
    for index in range(12):
        time.sleep(.3)
        print(index, player.status(), flush=True)
finally:
    player.close()

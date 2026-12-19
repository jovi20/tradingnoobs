"""Socket-activated backup bridge. No shell, file access or command arguments from callers."""
import json
from pathlib import Path
import subprocess
import sys
import time

folder = Path('/opt/tradingnoobs/backups')
command = sys.stdin.buffer.read(1)
if command not in (b'?', b'!'):
    sys.exit(1)
files = sorted(folder.glob('journal-*.cms'), reverse=True)
if command == b'!':
    if files and time.time() - files[0].stat().st_mtime < 60:
        print('{"cooldown":true}')
        sys.exit()
    subprocess.run(['systemctl', 'start', 'tn-backup.service'], check=True, stdout=subprocess.DEVNULL)
    files = sorted(folder.glob('journal-*.cms'), reverse=True)
print(json.dumps({
    'scheduled': subprocess.call(['systemctl', 'is-active', '--quiet', 'tn-backup.timer']) == 0,
    'files': [{'time': int(f.stat().st_mtime), 'bytes': f.stat().st_size} for f in files[:14]],
}))

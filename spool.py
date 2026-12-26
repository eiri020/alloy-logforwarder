"""Only retire sealed generations after the reader persisted EOF."""
from pathlib import Path
import re
import sys
import time


def maintain(base, active=None, state=Path('/data/alloy-logforwarder/positions')):
    parts = list(base.parent.glob(base.name+'.part-*'))
    if active is None:
        return max(parts, key=lambda p:p.stat().st_mtime_ns, default=base)
    older = [p for p in parts if p != active and time.time()-p.stat().st_mtime > 3600]
    if not older:
        return
    cursors = [f.read_text() for f in state.rglob('positions.yml')]
    for part in older:
        pattern = r'(?m)^ *[?] path: '+re.escape(str(part))+r'\n +labels: [^\n]*\n +: "([0-9]+)"$'
        offsets = [int(n) for text in cursors for n in re.findall(pattern,text)]
        if offsets == [part.stat().st_size]:
            part.unlink()


if __name__ == '__main__':
    if len(sys.argv)==2:
        print(maintain(Path(sys.argv[1])))
    else:
        maintain(Path(sys.argv[1]),Path(sys.argv[2]))

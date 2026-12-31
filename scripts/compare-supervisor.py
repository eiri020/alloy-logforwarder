"""Offline comparison. Pass the previous release's run.sh as argument."""
import hashlib
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ('homeassistant_core zigbee2mqtt mosquitto supervisor host dns audio '
           'multicast advanced_ssh esphome matter_server studio_code_server '
           'alloy_logforwarder').split()


def processor(path):
    body = path.read_text().split('>"$tmp_file"; then\n', 1)[1].split('\n      else', 1)[0]
    assert 'awk ' in body
    return ('set -eo pipefail; tmp_file=input; output_path=out; seen_file=seen; '
            'log(){ exit 1; }; process(){\n' + body.replace(
                '/usr/local/lib/alloy-logforwarder/supervisor_batch.py',
                '"$1/supervisor_batch.py"') + '\n}; process "$1"')


def run(script, folder, count):
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.monotonic()
    for source in SOURCES:
        rows = [f'{source}-{n}'.encode() for n in range(100)]
        known = [hashlib.sha256(line).hexdigest() for line in rows[:80]]
        with (folder/'seen').open('w') as f:
            for i in range(count - len(known)):
                f.write(f'{i:064x}\n')
            f.write('\n'.join(known)+'\n')
        with (folder/'seen').open('rb') as f:
            checksum = hashlib.file_digest(f, 'sha256')
        (folder/'out').write_bytes(b'')
        (folder/'input').write_bytes(b'\n'.join(rows + rows[75:] +
            [b'', b'\x1b[31mred\x1b[0m', b'red', b'final']))
        subprocess.run(['bash', '-c', script, 'test', ROOT], cwd=folder, check=True)
        expected = rows[80:] + [b'red', b'final']
        assert (folder/'out').read_bytes() == b'\n'.join(expected)+b'\n', source
        for line in expected:
            checksum.update(hashlib.sha256(line).hexdigest().encode()+b'\n')
        with (folder/'seen').open('rb') as f:
            assert hashlib.file_digest(f, 'sha256').digest() == checksum.digest(), source
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    print(len(SOURCES), 'sources, CPU seconds',
          round(after.ru_utime+after.ru_stime-before.ru_utime-before.ru_stime, 3),
          'wall seconds', round(time.monotonic()-start, 3),
          'peak child RSS KiB', after.ru_maxrss, flush=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as work:
        run(processor(Path(sys.argv[1])), Path(work), 100000)

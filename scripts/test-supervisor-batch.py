"""Offline regression tests for the Supervisor spool and its legacy index."""
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import supervisor_batch as batch


def hashes(lines):
    return b''.join(hashlib.sha256(line).hexdigest().encode() + b'\n' for line in lines)


class Collector(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name) / 'source.log'
        self.index = Path(tmp.name) / 'seen'

    def poll(self, data):
        subprocess.run([sys.executable, ROOT/'supervisor_batch.py', self.output,
                        self.index], input=data, check=True)

    def test_restart_and_order(self):
        self.index.write_bytes(hashes([b'old']))
        raw = b'old\n\n a \nold\n a \n\t\\\xff\nnu\x00l\nlast'
        self.poll(raw)
        self.poll(raw)
        expected = [b' a ', b'\t\\\xff', b'nul', b'last']
        self.assertEqual(self.output.read_bytes(), b'\n'.join(expected)+b'\n')
        self.assertEqual(self.index.read_bytes(), hashes([b'old'] + expected))

    def test_boundaries(self):
        for keys, size in [(2, 100), (100, 2)]:
            with patch.object(batch, 'MAX_KEYS', keys), patch.object(batch, 'MAX_BYTES', size):
                out, seen = io.BytesIO(), io.BytesIO()
                batch.collect(io.BytesIO(b'a\nb\na\nlong\nb\nc\n'), out, seen)
                self.assertEqual(out.getvalue(), b'a\nb\nlong\nc\n')
                self.assertEqual(seen.getvalue(), hashes([b'a', b'b', b'long', b'c']))

    def test_write_failures(self):
        out, seen = io.BytesIO(), io.BytesIO()
        with patch.object(out, 'flush', side_effect=OSError), self.assertRaises(OSError):
            batch.collect([b'x'], out, seen)
        self.assertEqual(seen.getvalue(), b'')
        out = io.BytesIO()
        with patch.object(seen, 'write', side_effect=OSError), self.assertRaises(OSError):
            batch.collect([b'x'], out, seen)
        self.assertEqual(out.getvalue(), b'x\n')
        self.assertEqual(seen.getvalue(), b'')
        batch.collect([b'x'], out, seen)
        self.assertEqual(out.getvalue(), b'x\nx\n')

    def test_supervisor_log_access(self):
        target = (b'2026-12-31 16:08:17.812+01:00 INFO (MainThread) '
                  b'[supervisor.api.middleware.security] /dns/logs access from local_alloy_logforwarder')
        keep = [target.replace(old, new) for old, new in [
            (b'INFO', b'WARNING'), (b'INFO', b'ERROR'), (b'INFO', b'DEBUG'),
            (b'security', b'other'), (b'/dns/', b'/other/'), (b'/dns/', b'/addons/new/'),
            (b'access from', b'no role for'), (b'/dns/logs', b'/dns/logs?x=1'),
            (b'local_alloy_logforwarder', b'other'), (b'INFO', b'INFO:')]]
        keep.extend([target+b'_other', target+b' failed', b'prefix '+target])
        drop = [target, target.replace(b'16:08:17.812+01:00', b'00:00:00Z')]
        for path in ('core', 'host', 'audio', 'multicast', 'supervisor',
                     'addons/45df7312_zigbee2mqtt', 'addons/core_mosquitto',
                     'addons/local_alloy_logforwarder', 'addons/a0d7b954_ssh',
                     'addons/5c53de3b_esphome', 'addons/core_matter_server',
                     'addons/a0d7b954_vscode'):
            entry = target.replace(b'/dns/', b'/' + path.encode() + b'/')
            drop.append(entry)
            keep.extend(entry.replace(b'INFO', level) for level in (b'WARNING', b'ERROR'))
        keep.append(target.replace(b'middleware.security] /dns/logs', b'proxy] WebSocket'))
        raw = b'\n'.join(drop + keep + drop) + b'\n'
        for slug, path, expected in [('dns', 'dns', drop+keep),
                                     ('supervisor', 'dns', drop+keep),
                                     ('supervisor', 'supervisor', keep)]:
            out = self.output.with_suffix('.'+slug+path)
            index = out.with_suffix(out.suffix+'.idx')
            for _ in range(3):
                subprocess.run([sys.executable, ROOT/'supervisor_batch.py', out, index,
                                slug, f'http://supervisor/{path}/logs'], input=raw, check=True)
            self.assertEqual(out.read_bytes(), b'\n'.join(expected)+b'\n')
            self.assertEqual(index.read_bytes(), hashes(expected))

    def test_host_levels(self):
        prefix = b'2026-12-29 12:35:07.686+01:00 javastraat '
        docker = prefix + b'dockerd[697]: time="2026-12-29T12:35:07.683+01:00" level='
        net = prefix + b'NetworkManager[74]: '
        drop = [docker+b'info msg="ready"', docker+b'debug msg="start"',
                docker.replace(b'dockerd', b'containerd')+b'trace msg="ok"',
                net+b'<info>  [123] carrier up']
        keep = [docker+b'error msg="healthcheck failed"', b'    at line 42',
                b'level=info in a stack trace', b'Caused by: connection lost',
                docker+b'warning msg="retry"', docker+b'fatal', docker+b'notice',
                docker+b'unknown', docker+b'info msg="connection failed"',
                prefix+b'kernel: veth disabled', prefix+b'bluetoothd[2]: no level',
                net+b'<warn> link down', net+b'<info> connection timed out',
                prefix+b'systemd[1]: example level=info', b'unstructured text']
        raw = b'\n'.join(drop + keep) + b'\n'
        for slug, path, expected in [('host', 'host', keep), ('host', 'dns', drop+keep),
                                     ('dns', 'host', drop+keep),
                                     ('supervisor', 'supervisor', drop+keep)]:
            out = self.output.with_suffix('.'+slug+path)
            index = out.with_suffix(out.suffix+'.idx')
            for _ in range(2):
                subprocess.run([sys.executable, ROOT/'supervisor_batch.py', out, index,
                                slug, f'http://supervisor/{path}/logs'], input=raw, check=True)
            self.assertEqual(out.read_bytes(), b'\n'.join(expected)+b'\n')
            self.assertEqual(index.read_bytes(), hashes(expected))

    def test_rotation(self):
        self.index.write_bytes(hashes([b'old']*65536 + [b'recent']*65536))
        with self.output.open('wb') as f:
            f.truncate(33554432)
        path = subprocess.check_output(['bash', '-c', """
            source <(sed '$d' run.sh)
            base_path=$1
            rotate_supervisor_buffers "$1" "$2"
            printf %s "$output_path"
        """, 'test', self.output, self.index], cwd=ROOT, text=True)
        self.assertTrue(path.startswith(str(self.output)+'.part-'))
        self.output = Path(path)
        self.poll(b'old\nrecent\nnew\n')
        self.assertEqual(self.output.read_bytes(), b'old\nnew\n')
        self.assertEqual(self.index.stat().st_size, 65538*65)


if __name__ == '__main__':
    unittest.main()

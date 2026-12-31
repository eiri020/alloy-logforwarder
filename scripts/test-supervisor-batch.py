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

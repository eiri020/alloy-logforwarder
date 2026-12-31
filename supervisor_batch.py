"""Append new Supervisor lines in first-seen order, one writer per source."""
import hashlib
import re
import sys

DNS_ACCESS = re.compile(
    rb"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
    rb" INFO (?:\([^()\r\n]+\) )?\[supervisor\.api\.middleware\.security\] "
    rb"/dns/logs access from local_alloy_logforwarder\r?"
)

MAX_KEYS = 4096
MAX_BYTES = 1024 * 1024


def append_batch(pending, spool, index):
    # Bound memory by the incoming batch, independent of the on-disk index.
    index.seek(0)
    for digest in index:
        pending.pop(digest, None)
        if not pending:
            return

    for digest, line in pending.items():
        # Flush output before recording the hash. Prefer replay to silent loss.
        spool.write(line)
        spool.flush()
        index.write(digest)
    index.flush()


def collect(lines, spool, index, *, supervisor=False):
    pending = {}
    size = 0
    for raw in lines:
        # Match Bash read -r on the newline-terminated output of awk.
        line = raw.removesuffix(b'\n').replace(b'\0', b'')
        if not line or (supervisor and DNS_ACCESS.fullmatch(line)):
            continue
        key = hashlib.sha256(line).hexdigest().encode('ascii') + b'\n'
        if key in pending:
            continue
        pending[key] = line + b'\n'
        size += len(line)
        if len(pending) >= MAX_KEYS or size >= MAX_BYTES:
            append_batch(pending, spool, index)
            pending.clear()
            size = 0
    if pending:
        append_batch(pending, spool, index)


if __name__ == '__main__':
    with open(sys.argv[1], 'ab') as output, open(sys.argv[2], 'a+b') as hashes:
        supervisor = sys.argv[3:] == ['supervisor', 'http://supervisor/supervisor/logs']
        collect(sys.stdin.buffer, output, hashes, supervisor=supervisor)

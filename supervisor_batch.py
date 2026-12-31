"""Append new Supervisor lines in first-seen order, one writer per source."""
import hashlib
import re
import sys

# Exact paths observed on Javastraat. Never infer permission from a suffix.
LOG_PATHS = frozenset({
    b"/core/logs", b"/supervisor/logs", b"/host/logs", b"/dns/logs",
    b"/audio/logs", b"/multicast/logs",
    b"/addons/45df7312_zigbee2mqtt/logs", b"/addons/core_mosquitto/logs",
    b"/addons/local_alloy_logforwarder/logs", b"/addons/a0d7b954_ssh/logs",
    b"/addons/5c53de3b_esphome/logs", b"/addons/core_matter_server/logs",
    b"/addons/a0d7b954_vscode/logs",
})
LOG_ACCESS = re.compile(
    rb"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
    rb" INFO (?:\([^()\r\n]+\) )?\[supervisor\.api\.middleware\.security\] "
    rb"(/[^ ]+) access from local_alloy_logforwarder\r?"
)

# /host/logs omits journal PRIORITY. Never infer a level from arbitrary
# message text or the default "info" label assigned later by Alloy.
HOST_ROUTINE = re.compile(
    rb"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
    rb" [^\s]+ (?:"
    rb'(?:dockerd|containerd)(?:\[\d+\])?: time="[^"\r\n]+" level=(?:info|debug|trace)'
    rb"|NetworkManager(?:\[\d+\])?: <(?:info|debug|trace)>"
    rb")(?:\s|$)"
)
HOST_PROBLEM = re.compile(
    rb"\b(?:warn(?:ing)?|err(?:or)?|fail(?:ed|ure)?|fatal|critical|panic|"
    rb"denied|timeout|timed out|unreachable|exception|traceback)\b", re.I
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


def collect(lines, spool, index, *, supervisor=False, host=False):
    pending = {}
    size = 0
    for raw in lines:
        # Match Bash read -r on the newline-terminated output of awk.
        line = raw.removesuffix(b'\n').replace(b'\0', b'')
        if not line:
            continue
        if host and HOST_ROUTINE.match(line) and not HOST_PROBLEM.search(line):
            continue
        if supervisor:
            access = LOG_ACCESS.fullmatch(line)
            if access and access[1] in LOG_PATHS:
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
        host = sys.argv[3:] == ['host', 'http://supervisor/host/logs']
        collect(sys.stdin.buffer, output, hashes, supervisor=supervisor, host=host)

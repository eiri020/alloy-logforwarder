"""ALLOY-02. Use two disposable app containers with one isolated /data volume."""
import re
import subprocess
import sys
import time
import uuid


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True, timeout=60,
                                   stderr=subprocess.STDOUT).strip()


def trial(image, baseline=False):
    volume = docker('volume', 'create', 'alloy02-' + uuid.uuid4().hex)
    try:
        for count in (20, 25):
            script = r"""set -eu
cat >/data/options.json <<'EOF'
{"loki_url":"http://127.0.0.1:9/loki/api/v1/push","sources":[],
 "supervisor_log_sources":[{"name":"probe","slug":"core","snippet":"/data/probe.alloy"}]}
EOF
cat >/data/probe.alloy <<'EOF'
loki.source.file "probe" {
  targets = [{"__path__" = "__SOURCE_PATH__"}]
  forward_to = [loki.echo.probe.receiver]
}
loki.echo "probe" {}
EOF
cat >/tmp/curl <<'EOF'
#!/bin/sh
for i in $(seq 1 "$COUNT"); do echo "replay-$i"; done
EOF
chmod +x /tmp/curl
export PATH="/tmp:$PATH" SUPERVISOR_TOKEN=fixture
exec /run.sh
"""
            cid = docker('run', '-d', '--pull=never', '--network=none', '--memory=256m',
                         '--log-driver=json-file', '-v', volume + ':/data',
                         '-e', 'COUNT='+str(count), '--entrypoint', '/bin/bash',
                         image, '-c', script)
            try:
                for _ in range(35):
                    logs = docker('logs', cid)
                    ids = [int(x) for x in re.findall(r'replay-(\d+)', logs)]
                    if count in ids:
                        break
                    time.sleep(1)
                expected = list(range(1 if baseline or count == 20 else 21, count+1))
                if sorted(ids) != expected:
                    raise RuntimeError((ids, logs[-700:]))
                time.sleep(12)
                if not baseline:
                    docker('exec', cid, 'sh', '-ec',
                           'cd /data/alloy-logforwarder; test -s positions/loki.source.file.probe/positions.yml; '
                           'test "$(wc -l <spool/homeassistant-core.log)" -eq "$COUNT"; '
                           'test "$(wc -l <spool/probe-log-lines.sha256)" -eq "$COUNT"')
                print(image, 'offered', count, 'read', len(ids), flush=True)
                docker('stop', '-t', '12', cid)
            finally:
                docker('rm', '-fv', cid)
    finally:
        docker('volume', 'rm', volume)


if __name__ == '__main__':
    trial(sys.argv[1], '--baseline' in sys.argv)

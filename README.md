# Alloy Logforwarder

[Features](#features) · [Requirements](#requirements) · [Documentation](#documentation) · [Screenshots](#screenshots) · [Supervisor buffers](#supervisor-buffers)

Forward selected Home Assistant logs to a Grafana Loki endpoint.

Alloy Logforwarder is a Home Assistant app for sending Home Assistant Core,
Supervisor, system and add-on logs to Loki with consistent labels such as
`host`, `site`, `service`, `app`, `source_type`, `environment`, `stream` and
`severity`.

Use it when Home Assistant already shows useful logs, but you also want to
search, filter, dashboard and alert on those logs in Grafana.

**Upgrading to 0.1.6?** [Migrate Core details into the sources list](DOCS.md#upgrading-to-016).

## Features

- Collects Home Assistant Core logs through the Supervisor API.
- Optionally collects structured Home Assistant Core system log details.
- Supports Supervisor, Host, DNS, Audio and Multicast logs.
- Supports add-on logs, including Mosquitto and Zigbee2MQTT presets.
- Allows custom `.alloy` snippets for additional add-ons.
- Forwards to an existing Loki endpoint.
- Keeps parsing and label mapping configurable per source.

### Log parsing

Core and host timestamps can include a UTC offset. Core logger names populate
`component`, with `integration` derived from Home Assistant and custom
component namespaces. An explicit entity reference can populate `entity_id`.
A traceback continuation can lack all three fields.

Zigbee2MQTT accepts plain and ANSI-coloured levels. OTA availability messages
supply `device`. Publish failures can also supply `friendly_name`, `topic` and
`payload_type`. These values stay in the packed JSON. Routine MQTT publish
lines are filtered before ingestion. The generic preset recognises dockerd
level fields and SSH read/write errors. Use `severity` for filtering.

## Requirements

- Home Assistant OS.
- A reachable Grafana Loki endpoint.
- Grafana or another Loki-compatible viewer for searching the logs.

This app has only been tested with Home Assistant OS. Other Home Assistant
installation types should be treated as experimental until validated.

## Documentation

- [Configuration reference](DOCS.md#configuration-reference) covers all options, Core selection and persistent storage under the original spool paths.
- User documentation: [DOCS.md](DOCS.md)
- Developer documentation: [DEVELOPING.md](DEVELOPING.md)
- Changelog: add `CHANGELOG.md` before publishing releases.

## Screenshots

Screenshot placeholders and the required image checklist are documented in
[DOCS.md](DOCS.md#image-checklist).

## Supervisor buffers

The collector opens a new segment at 32 MiB. Alloy discovers segments every
five seconds and resumes each filename using its own persistent offset.
Closed parts are removed only after one hour and a saved EOF position.
The original file stays in place. Legacy .1 files require manual reconciliation.
Before hashing, the Supervisor collector skips exact INFO access messages
from `supervisor.api.middleware.security` for `local_alloy_logforwarder`
on the 13 log paths listed in [LOG_PATHS](supervisor_batch.py).
These messages confirm authorization only. Request failures, warnings,
other callers, unfamiliar paths, WebSocket events and the retrieved logs
remain visible. Polling intervals are unchanged.

Only the host collector reading `/host/logs` skips routine records with an
explicit info, debug or trace level in Docker, containerd or NetworkManager
headers. Messages with recognized problem indicators pass through. The
Supervisor text export omits journal priority, so unclassified messages
and continuation lines stay visible even when Alloy labels them as info.
The journal on the host remains available for full incident timelines.

Each source checks up to 4,096 distinct lines or 1 MiB per batch, whichever
comes first. A single longer line stays intact. The collector scans the saved
hashes once per batch and appends new lines in order. A failure between
writing a line and saving its hash can replay that line on the next poll.
The deduplication index retains 65,536 hashes when it reaches 131,072 entries.
Default spools and line hashes live in `/data/alloy-logforwarder/spool`.
A symlink keeps `/tmp/alloy-logforwarder` in position keys.

The app commits pushes to `/data/alloy-logforwarder/buffer.sqlite` before
acknowledging them. The 128 MiB queue reserves 256 MiB free space. Inspect
`http://127.0.0.1:3101/metrics` inside the app for backlog, free space and
quarantine. Check rejected batches before changing destinations. When storage
fills, retries are finite. Keep backups private and preserve the database,
its WAL and the positions directory together.

## Offline Supervisor regression checks

Run `python3 scripts/test-supervisor-batch.py` from the app directory. For
a comparison use a disposable Linux container with the app tools and Python
3.11 or newer. Supply the previous collector script from a trusted checkout.
The comparison executes the processing section of that script.

```sh
python3 scripts/compare-supervisor.py /test/old.sh
python3 scripts/compare-supervisor.py run.sh
```

Each run uses 13 synthetic source snapshots and 100,000 saved hashes per
source. It verifies the complete spool and index against the same expected
output. CPU time covers processing children, wall time includes fixture
creation, and peak RSS is the largest child process. Measure whole-app
memory and CPU separately under normal load.

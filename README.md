# Alloy Logforwarder

[Features](#features) · [Requirements](#requirements) · [Documentation](#documentation) · [Screenshots](#screenshots) · [Supervisor buffers](#supervisor-buffers)

Forward selected Home Assistant logs to a Grafana Loki endpoint.

Alloy Logforwarder is a Home Assistant app for sending Home Assistant Core,
Supervisor, system and add-on logs to Loki with consistent labels such as
`host`, `site`, `service`, `app`, `source_type`, `environment`, `stream` and
`severity`.

Use it when Home Assistant already shows useful logs, but you also want to
search, filter, dashboard and alert on those logs in Grafana.

**Upgrading to 0.1.5?** [Check the Core source before updating](DOCS.md#upgrading-from-014-or-earlier).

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
The deduplication index retains 65,536 hashes when it reaches 131,072 entries.
Default spools and line hashes live in `/data/alloy-logforwarder/spool`.
A symlink keeps `/tmp/alloy-logforwarder` in position keys.

The app commits pushes to `/data/alloy-logforwarder/buffer.sqlite` before
acknowledging them. The 128 MiB queue reserves 256 MiB free space. Inspect
`http://127.0.0.1:3101/metrics` inside the app for backlog, free space and
quarantine. Check rejected batches before changing destinations. When storage
fills, retries are finite. Keep backups private and preserve the database,
its WAL and the positions directory together.

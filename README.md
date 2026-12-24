# Alloy Logforwarder

Forward selected Home Assistant logs to a Grafana Loki endpoint.

Alloy Logforwarder is a Home Assistant app for sending Home Assistant Core,
Supervisor, system and add-on logs to Loki with consistent labels such as
`host`, `site`, `service`, `app`, `source_type`, `environment`, `stream` and
`severity`.

Use it when Home Assistant already shows useful logs, but you also want to
search, filter, dashboard and alert on those logs in Grafana.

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

- User documentation: [DOCS.md](DOCS.md)
- Developer documentation: [DEVELOPING.md](DEVELOPING.md)
- Changelog: add `CHANGELOG.md` before publishing releases.

## Screenshots

Screenshot placeholders and the required image checklist are documented in
[DOCS.md](DOCS.md#image-checklist).

### Supervisor buffers (0.1.3)

Before each poll the collector rotates a spool at 32 MiB to one previous
generation and retains the most recent 65,536 hashes when the deduplication
file reaches 131,072 entries. Each threshold can be exceeded by one poll.
Default spools and line hashes live in `/data/alloy-logforwarder/spool`.
A symlink keeps the original `/tmp/alloy-logforwarder` path in position keys.
Alloy state lives in `/data/alloy-logforwarder/positions`. Custom paths outside
the default tree need their own persistent storage. Protect app backups as logs
can contain private data. During extended backpressure unread lines may be
lost on rotation, and older repeated lines can reappear after hash expiry.
This does not change central Loki retention.

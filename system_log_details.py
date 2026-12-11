"""Forward changed Home Assistant system log records to Loki."""
import argparse
import asyncio
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

ALLOWED_LEVELS = {
    "WARNING": "warning",
    "ERROR": "error",
    "CRITICAL": "error",
    "FATAL": "error",
}


def stamp(value):
    return datetime.fromtimestamp(float(value), timezone.utc).isoformat()


def integration_id(logger):
    parts = logger.split(".")
    if parts[0] == "custom_components" and len(parts) > 1:
        return parts[1]
    if parts[:2] == ["homeassistant", "components"] and len(parts) > 2:
        return parts[2]
    return ""


def details(entry, manifests):
    level = str(entry.get("level", "")).upper()
    if level not in ALLOWED_LEVELS:
        return None

    logger = entry["name"]
    integration = integration_id(logger)
    metadata = manifests.get(integration, {})
    source = entry.get("source") or ""
    if isinstance(source, (list, tuple)):
        source = ":".join(map(str, source))
    messages = entry.get("message") or []
    if isinstance(messages, str):
        messages = [messages]
    first = stamp(entry["first_occurred"])
    identity = json.dumps([logger, source, first, level], separators=(",", ":"))
    return {
        "event_id": hashlib.sha256(identity.encode()).hexdigest()[:20],
        "level": level.lower(),
        "niveau": ALLOWED_LEVELS[level],
        "logger": logger,
        "integration": integration,
        "integration_name": metadata.get("name", ""),
        "documentation": metadata.get("documentation", ""),
        "issue_tracker": metadata.get("issue_tracker", ""),
        "source": source,
        "first_occurred": first,
        "last_logged": stamp(entry["timestamp"]),
        "occurrences": entry["count"],
        "message": str(messages[-1]) if messages else "",
        "messages": "\n\n".join(map(str, messages)),
        "traceback": str(entry.get("exception") or ""),
    }


def changed_records(entries, prior, manifests):
    updated = {}
    changed = []
    for entry in entries:
        try:
            record = details(entry, manifests)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if record is None:
            continue
        payload = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        key = record["event_id"]
        digest = hashlib.sha256(payload.encode()).hexdigest()
        updated[key] = digest
        if prior.get(key) != digest:
            changed.append((record["niveau"], payload))
    return updated, changed


async def system_log(session, token, manifests):
    async with session.ws_connect(
        "http://supervisor/core/websocket",
        headers={"Authorization": f"Bearer {token}"},
        timeout=10,
    ) as websocket:
        if (await websocket.receive_json())["type"] != "auth_required":
            raise ValueError("unexpected authentication response")
        await websocket.send_json({"type": "auth", "access_token": token})
        if (await websocket.receive_json())["type"] != "auth_ok":
            raise ValueError("Home Assistant authentication failed")
        await websocket.send_json({"type": "system_log/list", "id": 1})
        response = await websocket.receive_json()
        if response.get("id") != 1 or not response.get("success"):
            raise ValueError("system_log/list failed")
        if not isinstance(response.get("result"), list):
            raise ValueError("unexpected system log format")
        entries = response["result"]
        integrations = {integration_id(str(e.get("name", ""))) for e in entries} - {""}
        for request_id, integration in enumerate(sorted(integrations - manifests.keys()), 2):
            await websocket.send_json({"type": "manifest/get", "integration": integration, "id": request_id})
            reply = await websocket.receive_json()
            metadata = reply.get("result") if reply.get("id") == request_id and reply.get("success") else None
            manifests[integration] = {
                k: metadata[k] for k in ("name", "documentation", "issue_tracker") if metadata.get(k)
            } if isinstance(metadata, dict) else {}
        return entries


async def run(options):
    import aiohttp

    checkpoint = Path("/data/system-log-details-checkpoint.json")
    try:
        prior = json.loads(checkpoint.read_text())
    except (OSError, ValueError):
        prior = {}
    labels = {
        "host": options.host,
        "site": options.site,
        "environment": options.environment,
        "app": "homeassistant",
        "service": "homeassistant",
        "source_type": "ha-core-details",
        "logbron": "ha-core",
        "stream": "system-log",
    }
    token = os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HASSIO_TOKEN")
    if not token:
        raise SystemExit("system log details: Supervisor token unavailable")

    timeout = aiohttp.ClientTimeout(total=15)
    failure = None
    manifests = {}
    async with aiohttp.ClientSession(timeout=timeout) as session:
        while True:
            try:
                entries = await asyncio.wait_for(system_log(session, token, manifests), timeout=15)
                updated, changed = changed_records(entries, prior, manifests)
                if changed:
                    now = time.time_ns()
                    grouped = {}
                    for index, (level, payload) in enumerate(changed):
                        grouped.setdefault(level, []).append([str(now + index), payload])
                    streams = [
                        {"stream": dict(labels, ha_niveau=level, severity="warn" if level == "warning" else "error"),
                         "values": values}
                        for level, values in grouped.items()
                    ]
                    async with session.post(options.loki_url, json={"streams": streams}) as response:
                        if response.status != 204:
                            raise ValueError(f"Loki HTTP {response.status}")
                if prior != updated:
                    pending = checkpoint.with_suffix(".tmp")
                    pending.write_text(json.dumps(updated))
                    pending.replace(checkpoint)
                    prior = updated
                if failure is not None:
                    print("[alloy-logforwarder] system log details: collector recovered", flush=True)
                failure = None
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, TypeError, KeyError) as error:
                message = str(error) if isinstance(error, ValueError) else type(error).__name__
                if failure != message:
                    print(f"[alloy-logforwarder] system log details: {message}", flush=True)
                    failure = message
            await asyncio.sleep(options.interval)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--loki-url", required=True)
    parser.add_argument("--host", required=True)
    parser.add_argument("--site", required=True)
    parser.add_argument("--environment", required=True)
    parser.add_argument("--interval", type=int, default=60)
    options = parser.parse_args()
    options.interval = max(15, options.interval)
    asyncio.run(run(options))


if __name__ == "__main__":
    main()

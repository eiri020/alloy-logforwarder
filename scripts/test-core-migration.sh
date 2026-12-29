#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# Load only the runtime functions. Do not start collectors or access /data.
# shellcheck disable=SC1090
source <(sed '$d' run.sh)
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
migrate() {
  jq -e -f scripts/migrate-core.jq >"$dir/new.json"
  jq -e -f scripts/migrate-core.jq "$dir/new.json" | cmp - "$dir/new.json"
  jq -e 'keys | all(startswith("supervisor_core_logs_") | not)' "$dir/new.json" >/dev/null
  supervisor_log_sources_json "$dir/new.json" >"$dir/active.json"
}

for input in '{}' '{"supervisor_core_logs_enabled":false}' '{"supervisor_log_sources":[]}'; do
  migrate <<<"$input"
  jq -e 'length == 0' "$dir/active.json" >/dev/null
done

migrate <<'JSON'
{"supervisor_core_logs_enabled":true,"supervisor_core_logs_path":"/tmp/old.log",
 "supervisor_core_logs_poll_interval":45,"service_label":"svc","app_label":"app",
 "stream_label":"core","source_type_label":"old","sources":[],
 "supervisor_log_sources":[{"enabled":false,"slug":"dns"}]}
JSON
jq -e 'length == 1 and .[0] == {
  enabled:true, name:"homeassistant_core_supervisor", slug:"core",
  endpoint:"core/logs", path:"/tmp/old.log", poll_interval:45,
  snippet:"/etc/alloy-logforwarder/snippets/homeassistant-core.alloy",
  service:"svc", app:"app", stream:"core", source_type:"old"
}' "$dir/active.json" >/dev/null
jq -e '.sources == [] and .supervisor_log_sources[0].enabled == false' "$dir/new.json" >/dev/null

for slug in core dns; do
  jq -n --arg slug "$slug" '{supervisor_core_logs_enabled:true,
    supervisor_log_sources:[{enabled:true,slug:$slug}]}' >"$dir/old.json"
  migrate <"$dir/old.json"
  jq -e --arg slug "$slug" 'length == 1 and .[0].slug == $slug' "$dir/active.json" >/dev/null
done

echo '{"supervisor_core_logs_enabled":true}' >"$dir/old.json"
supervisor_log_sources_json "$dir/old.json" | jq -e 'length == 0' >/dev/null
migrate <"$dir/old.json"
jq -e 'length == 1 and .[0].poll_interval == 30 and .[0].path == "/tmp/alloy-logforwarder/homeassistant-core.log"' "$dir/active.json" >/dev/null
echo 'Core source migration tests passed'

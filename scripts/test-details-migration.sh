#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck disable=SC1090
source <(sed '$d' run.sh)
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
migrate() {
  jq -e -f scripts/migrate-details.jq >"$dir/new.json"
  jq -e -f scripts/migrate-details.jq "$dir/new.json" | cmp - "$dir/new.json"
  jq -e 'keys | all(startswith("system_log_details_") | not)' "$dir/new.json" >/dev/null
  supervisor_log_sources_json "$dir/new.json" >"$dir/active.json"
}
for input in '{}' '{"system_log_details_enabled":false}'; do
  migrate <<<"$input"
  jq -e 'length == 0' "$dir/active.json" >/dev/null
done
migrate <<'JSON'
{"system_log_details_enabled":true,"system_log_details_poll_interval":90,
 "supervisor_log_sources":[{"enabled":true,"slug":"core","name":"old","source_type":"ha-core"}]}
JSON
jq -e 'length==2 and .[0].name=="old" and .[1]=={
  enabled:true,name:"homeassistant_core_details",source_type:"ha-core-details",poll_interval:90
}' "$dir/active.json" >/dev/null
migrate <<'JSON'
{"supervisor_log_sources":[{"enabled":true,"name":"details","source_type":"ha-core-details"}]}
JSON
jq -e 'length==1 and .[0].poll_interval==60' "$dir/active.json" >/dev/null
jq '.supervisor_log_sources += .supervisor_log_sources' "$dir/new.json" >"$dir/duplicate.json"
if supervisor_log_sources_json "$dir/duplicate.json" 2>"$dir/error"; then
  exit 1
fi
grep -q 'Only one active' "$dir/error"
echo 'Details migration tests passed'

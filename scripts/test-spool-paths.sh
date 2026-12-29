#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck disable=SC1090
source <(sed '$d' run.sh)
file=$(mktemp)
trap 'rm -f "$file"' EXIT
jq -n '{supervisor_log_sources: (
  ("core supervisor host dns audio multicast a0d7b954_ssh 5c53de3b_esphome core_matter_server a0d7b954_vscode core_mosquitto example" | split(" ") | map({slug:.})) +
  [{slug:"host",path:"/custom.log"}, {source_type:"ha-core-details"}, {slug:"dns",enabled:false}]
)}' >"$file"
supervisor_log_sources_json "$file" | jq -e '
  map(.path) == ((["homeassistant-core","extra/supervisor","extra/host","extra/dns",
  "extra/audio","extra/multicast","extra/advanced_ssh","extra/esphome","extra/matter_server",
  "extra/studio_code_server","addons/core_mosquitto","addons/example"]
  | map("/tmp/alloy-logforwarder/" + . + ".log")) + ["/custom.log",null])'

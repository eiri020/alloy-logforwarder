# Convert the options object before updating the Supervisor schema.
def legacy_core:
  [{
    enabled: true,
    name: "homeassistant_core_supervisor",
    slug: "core",
    endpoint: "core/logs",
    path: (.supervisor_core_logs_path // "/tmp/alloy-logforwarder/homeassistant-core.log"),
    snippet: "/etc/alloy-logforwarder/snippets/homeassistant-core.alloy",
    service: (.service_label // "homeassistant"),
    app: (.app_label // "homeassistant"),
    source_type: (.source_type_label // "ha-core"),
    stream: (.stream_label // "events"),
    poll_interval: (.supervisor_core_logs_poll_interval // 30)
  }];

if type != "object" or has("options") then
  error("Expected the app options object, not a Supervisor response")
elif (has("supervisor_log_sources") and (.supervisor_log_sources | type) != "array") then
  error("Expected supervisor_log_sources to be an array")
elif (has("supervisor_core_logs_enabled") and (.supervisor_core_logs_enabled | type) != "boolean") then
  error("Expected a boolean Core switch")
else
  .supervisor_log_sources //= []
  | if .supervisor_core_logs_enabled == true and
       (any(.supervisor_log_sources[]; (has("enabled") | not) or .enabled == true) | not)
    then .supervisor_log_sources += legacy_core
    else . end
  | del(.supervisor_core_logs_enabled, .supervisor_core_logs_path, .supervisor_core_logs_poll_interval)
end

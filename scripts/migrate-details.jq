# Apply to the saved options object, after migrate-core.jq if needed.
if type != "object" or has("options") then
  error("Expected the app options object")
elif has("supervisor_log_sources") and (.supervisor_log_sources | type) != "array" then
  error("Expected an array of Supervisor sources")
elif has("system_log_details_enabled") and (.system_log_details_enabled | type) != "boolean" then
  error("Expected a boolean detail switch")
else
  .supervisor_log_sources //= []
  | if any(.supervisor_log_sources[]; .source_type == "ha-core-details") then .
    else .supervisor_log_sources += [{
      enabled: (.system_log_details_enabled // false),
      name: "homeassistant_core_details",
      source_type: "ha-core-details",
      poll_interval: (.system_log_details_poll_interval // 60)
    }] end
  | del(.system_log_details_enabled, .system_log_details_poll_interval)
end

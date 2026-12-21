# Yonyou Intelligent Delivery Platform

On Windows, configure the top-level `mcpServers.local_database` in `~/.claude.json`. Back up the file first and preserve other entries. The bridge reads this shared registration when starting a new engine and regenerates its own Codex configuration.

```json
"local_database": {
  "command": "<ABSOLUTE_MCP_PROJECT_PATH>/.venv/Scripts/database-mcp.exe",
  "args": ["serve"],
  "env": {
    "DB_MCP_PROJECT_ROOT": "<ABSOLUTE_MCP_PROJECT_PATH>",
    "DB_MCP_BRIDGE_READONLY": "1"
  }
}
```

Run `uv sync` in the MCP project before using the installed executable. This avoids the bridge sandbox having to write to the uv cache at startup. The opt-in disables local SQL audit files and hides write and setup tools when the bridge home or Windows `YonyouBridge.exe` ancestry is detected. Other clients retain their normal audit and write controls. If the bridge identity cannot be detected, normal controls remain active.

Restart the bridge engine and start a new conversation. Confirm the read tools are exposed, call `list_connections`, and run a permitted read query to verify connectivity. Listing profiles alone does not verify a database connection. The shared registration is also visible to Claude Code. Do not place credentials in the registration.

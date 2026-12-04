# WorkBuddy setup

WorkBuddy Connectors support MCP plus Skill. A local database connector uses one STDIO MCP server; it runs on the user's computer and uses that computer's VPN route. WorkBuddy's Connector `mcp.json` supports `command`, `args`, `env`, and `cwd`. `cwd` requires WorkBuddy 4.22.15 or newer.

Add the server to the Connector's `mcp.json`:

```json
{
  "mcpServers": {
    "local-database": {
      "type": "stdio",
      "command": "uv",
      "args": [
        "run",
        "--project",
        "<ABSOLUTE_MCP_PROJECT_PATH>",
        "database-mcp"
      ],
      "cwd": "<ABSOLUTE_MCP_PROJECT_PATH>",
      "env": {
        "DB_MCP_PROJECT_ROOT": "<ABSOLUTE_MCP_PROJECT_PATH>"
      }
    }
  }
}
```

Use the full path to `uv` if the WorkBuddy process cannot resolve it from PATH. Replace `<ABSOLUTE_MCP_PROJECT_PATH>` in the configuration with the local project path on Windows or macOS. For an environment-variable connection, add `DB_MCP_*` settings to `env` using WorkBuddy's local environment interpolation. Do not add real passwords to the connector package. Profile-file and environment connections load together by default; set `DB_MCP_CONFIG_MODE` to `both` if the connector explicitly sets it to `profile` or `environment`. Use unique aliases across the two sources.

The Connector Skill entry is `skills/database-mcp/SKILL.md`. Copy the global `~/.agents/skills/database-mcp/` directory into the Connector package as `skills/database-mcp/` when the package workflow supports supporting files, preserving the `references/` relative paths. WorkBuddy's documented format specifies `SKILL.md` but does not establish that sibling references are automatically loaded; verify reference access in the installed workflow and keep the core safety rules in `SKILL.md`. The Connector package structure is `connector-meta.json`, `mcp.json`, `icon.svg`, and `skills/database-mcp/`; importing or publishing a Connector follows WorkBuddy's current Connector process. For a personal local setup, configure the STDIO connection in the installed Connector and keep it on the same computer as the VPN connection.

Restart or reconnect the Connector and confirm the database MCP tools appear. Then use `list_connections` to see loaded profile aliases; an empty list means no database profile is configured, and a listed profile does not prove database reachability. Follow the shared Skill's explicit numbered connection setup choices and verify reachability only after a database operation succeeds.

After the tools are available, if the user selects profile-file plus system credential-store setup, the shared Skill can call `open_connection_setup_terminal` to open the visible local wizard. The MCP uses the registered project root and its active Python interpreter. If the launcher fails, use the manual configuration command in a visible terminal.

Official reference: [WorkBuddy Connector guide](https://open.workbuddy.cn/docs/connector).

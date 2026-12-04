# Cursor setup

Create `.cursor/mcp.json` in the current project, or use `~/.cursor/mcp.json` for a global server. Cursor starts STDIO servers locally. The current configuration fields are `type`, `command`, `args`, `env`, and `envFile`; use an absolute `uv` command path if needed.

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
      "env": {
        "DB_MCP_PROJECT_ROOT": "<ABSOLUTE_MCP_PROJECT_PATH>"
      }
    }
  }
}
```

Use the absolute project path for Windows or macOS in the configuration examples above, replacing `<ABSOLUTE_MCP_PROJECT_PATH>` with the local path. For an environment-variable connection, set `DB_MCP_*` values in the server's `env` or reference a private `envFile`; do not put real passwords into a shared project file. Profile-file and environment connections load together by default. If this config explicitly sets `DB_MCP_CONFIG_MODE` to `profile` or `environment`, change it to `both` to load both sources. Use unique aliases across the two sources. Profile passwords remain in the OS credential store.

## Skill discovery

Cursor discovers the shared Skill from the global `~/.agents/skills/database-mcp/` directory. Keep the complete directory, including `references/`, together so relative links resolve.

Restart Cursor and check the MCP Logs output panel if the server does not connect. On Windows, Cursor's MCP Network Controls may require an administrator to allow the command server to run without sandboxing; Windows does not support Cursor's command-server sandbox. A local stdio server is required for reaching databases over the local VPN.

Follow the globally installed `database-mcp` Skill before using a tool.

Registering the local server does not configure a database profile. After restart, confirm the MCP tools appear, then use `list_connections` to view loaded profile aliases. An empty list means no database profile is configured; a listed profile is not proof of database reachability. Follow the shared Skill's explicit numbered connection setup choices and verify a connection only after a read-only database operation succeeds.

After the tools are available, if the user selects profile-file plus system credential-store setup, the shared Skill can call `open_connection_setup_terminal` to open the visible local wizard. The MCP uses the registered project root and its active Python interpreter. If the launcher fails, use the manual configuration command in a visible terminal.

Official reference: [Cursor MCP configuration](https://cursor.com/docs/mcp).

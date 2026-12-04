# Codex setup

Codex Desktop, CLI, and IDE extension share MCP configuration in `~/.codex/config.toml`. A trusted project may instead contain `.codex/config.toml`. Local STDIO configuration uses `command`, `args`, and optional `cwd`/`env`.

Add a server entry. Use the absolute path to `uv` if Codex cannot find it on its PATH.

```toml
[mcp_servers.local_database]
command = "uv"
args = ["run", "--project", "<ABSOLUTE_MCP_PROJECT_PATH>", "database-mcp"]
cwd = "<ABSOLUTE_MCP_PROJECT_PATH>"
default_tools_approval_mode = "writes"

[mcp_servers.local_database.env]
DB_MCP_PROJECT_ROOT = "<ABSOLUTE_MCP_PROJECT_PATH>"
```

Examples of path format:

- Windows: `<ABSOLUTE_MCP_PROJECT_PATH>`
- macOS: `<ABSOLUTE_MCP_PROJECT_PATH>`

For an environment-variable connection, add the `DB_MCP_*` variables to the local `[mcp_servers.local_database.env]` table or the local OS environment. Profile-file and environment connections load together by default. If this config already sets `DB_MCP_CONFIG_MODE` to `profile` or `environment`, change it to `both` to load both sources. Use unique aliases across the two sources. Do not put passwords into a shared project-scoped configuration.

## Skill discovery

The shared Skill is installed globally under `~/.agents/skills/database-mcp/` and is available across projects. Keep the complete directory, including `references/`, together so relative links resolve.

Restart the Codex app or reload the MCP server list, then confirm database MCP tools are exposed. Call `list_connections` to see which database profiles were loaded; this lists profile metadata and does not test database reachability. Follow the `database-mcp` Skill before using a tool.

If the Skill instructions load but database tools are absent, the MCP server is not available in that Codex session. Check that the entry above is in the active Codex config, then restart/reload Codex and confirm the database tools appear before doing database work. Registering the local server does not configure a database profile; if `list_connections` is empty, follow the explicit numbered setup choices in the shared Skill. Do not describe the Skill as having enabled the MCP or describe a loaded profile as a verified database connection.

After the tools are available, if the user selects profile-file plus system credential-store setup, the shared Skill can call `open_connection_setup_terminal` to open the visible local wizard. The MCP uses the registered project root and its active Python interpreter. If the launcher fails, use the manual configuration command in a visible terminal.

Official reference: [Codex MCP configuration](https://learn.chatgpt.com/docs/extend/mcp).

# Install and connect the MCP in an agent client

Read this reference when the user asks to install, connect, enable, start, or troubleshoot the database MCP or its Skill in an agent application. This is client setup guidance; database credentials are configured separately through [connection guidance](connections.md).

## Interactive setup

1. If the client is not clear from the request, ask which one they use: **Codex, Cursor, WorkBuddy, Claude Code, or the Yonyou Intelligent Delivery Platform**. Do not ask if they already named it.
2. Determine Windows or macOS from context when possible. Ask only if it is unknown and changes the paths or commands.
3. Ask for the MCP project path and the full `uv` command only if they are needed and not already known.
4. Explain that all of these clients run the same local Python STDIO MCP. Their differences are the MCP config location and Skill discovery/package method.
5. Guide the user through the steps for their selected client below. Give the exact target path and adapt the sample to their project path and `uv` command.
6. Keep database passwords out of chat and shared MCP client configuration. Use the local profile/keyring setup or private environment configuration described in [connection guidance](connections.md).
7. After setup, ask the user to restart/reload the client. Confirm MCP tools are exposed before saying the local server is available. Then call `list_connections`: aliases mean profiles were loaded, while an empty list means no database profile is configured. Do not call this a database connection test; see `connections.md` for the explicit next-step choices and verification flow.

## Open profile setup from the connected MCP

After the client exposes the local database MCP tools, the Skill can call `open_connection_setup_terminal` when the user has chosen profile-file plus system-credential-store setup. The running server uses the registered `DB_MCP_PROJECT_ROOT` and its active Python interpreter, so the user does not need to retype the project path or `uv` command. The tool opens a visible Windows console or macOS Terminal window and runs only the existing `database-mcp configure` wizard. It does not save a profile until the user completes the prompts. Do not call it before the user chooses this storage method or for environment-variable setup.

If the MCP tools are not loaded yet, or the launcher reports an error, continue with the selected client's manual registration/setup instructions and give the exact command in a visible terminal. After the user finishes the wizard, ask them to reload the MCP and verify the alias with `list_connections`; that verifies profile loading, not database reachability.

## When the Skill loads but database tools are missing

State the two facts separately: the Skill instructions loaded, but the database MCP server is not available in the current client session. Do not describe the MCP as enabled or connected, and do not leave the user with a vague instruction to make tools available. Loading the Skill alone does not add a client MCP entry; the client starts the process only after its MCP configuration is reloaded. Guide the user through the selected client's configuration below, then have the client restart or reload its MCP server list. Say the server is available only after the database tools are visible. If the client is already clear, continue its setup steps without asking which client the user uses.

Registering the MCP server does not require database credentials. After tools appear, use `list_connections` to determine whether any database profiles are loaded. If none are present, follow the explicit numbered choices in `connections.md`; do not imply the database is connected.

If the user invoked the Skill without stating a database task, give the truthful status and start the known client's connection/setup flow instead of asking a generic question about the database task.

## Install the MCP project and database driver

From the MCP project directory, install the core package and only the database drivers the user needs:

```powershell
uv sync --extra mysql
```

Replace `mysql` with `oracle`, `dameng`, `sqlserver`, or `postgres`; pass multiple `--extra` options for multiple drivers. Confirm Python 3.11 or 3.12 and `uv` are available. Driver-specific native requirements are in [connection guidance](connections.md).

This repository packages the distributable Skill at `.agents/skills/database-mcp/`, including all files in this directory and `references/`. For Codex and Cursor, copy this entire directory to the global `~/.agents/skills/database-mcp/` location so it is available across projects. For Claude Code, copy the entire directory to `~/.claude/skills/database-mcp/` or the current project's `.claude/skills/database-mcp/`; `.agents/skills/` is not Claude Code's automatic discovery path. Do not copy the Skill into every business project. WorkBuddy uses its Connector packaging flow described below.

Read-connection selection is scoped to the current conversation, not the user-level `~/AGENTS.md` or client configuration. A new conversation starts without a selected alias; after `list_connections`, the user may choose a current-conversation default or a one-task profile. Do not carry a conversation binding across chats. If the current conversation has no binding, use the regular numbered connection-selection flow.

## Codex

Codex Desktop, CLI, and IDE extension use `~/.codex/config.toml`; a trusted project can instead use `.codex/config.toml`. Add this server entry, replacing the paths with the user's actual paths:

```toml
[mcp_servers.local_database]
command = "uv"
args = ["run", "--project", "<ABSOLUTE_MCP_PROJECT_PATH>", "database-mcp"]
cwd = "<ABSOLUTE_MCP_PROJECT_PATH>"
default_tools_approval_mode = "writes"

[mcp_servers.local_database.env]
DB_MCP_PROJECT_ROOT = "<ABSOLUTE_MCP_PROJECT_PATH>"
```

Use `<ABSOLUTE_MCP_PROJECT_PATH>` for the local MCP project path. If Codex cannot find `uv`, use its full executable path. Codex discovers the globally installed Skill from `~/.agents/skills/database-mcp/`.

## Cursor

Use `~/.cursor/mcp.json` for a user-wide server or `.cursor/mcp.json` in the project where the MCP config should be stored. The client config file may live in a project even though the Skill itself is global.

```json
{
  "mcpServers": {
    "local-database": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "--project", "<ABSOLUTE_MCP_PROJECT_PATH>", "database-mcp"],
      "env": {
        "DB_MCP_PROJECT_ROOT": "<ABSOLUTE_MCP_PROJECT_PATH>"
      }
    }
  }
}
```

Use `<ABSOLUTE_MCP_PROJECT_PATH>` for the local MCP project path, or escape backslashes in JSON. If Cursor cannot find `uv`, use its full executable path. Cursor discovers the Skill from the global `~/.agents/skills/database-mcp/` location.

On Windows, Cursor's MCP Network Controls may require an administrator to allow its command server to run without sandboxing. After restart, check Cursor's MCP Logs if the server does not connect.

## WorkBuddy

WorkBuddy connects an MCP through a Connector package. Configure one local STDIO server in the Connector's `mcp.json`:

```json
{
  "mcpServers": {
    "local-database": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "--project", "<ABSOLUTE_MCP_PROJECT_PATH>", "database-mcp"],
      "cwd": "<ABSOLUTE_MCP_PROJECT_PATH>",
      "env": {
        "DB_MCP_PROJECT_ROOT": "<ABSOLUTE_MCP_PROJECT_PATH>"
      }
    }
  }
}
```

WorkBuddy's Connector package uses `connector-meta.json`, `mcp.json`, `icon.svg`, and `skills/database-mcp/SKILL.md`. Copy the full global Skill folder into `skills/database-mcp/` when the Connector packaging workflow supports its `references/` files, preserving relative paths. WorkBuddy documents the `SKILL.md` entry but does not guarantee sibling references are automatically loaded. Verify the installed workflow before relying on them. `cwd` requires WorkBuddy 4.22.15 or newer.

Use the full `uv` path if the WorkBuddy process cannot resolve it. Use `${VAR}` only for locally configured environment values; never write a real database password into a Connector package. Restart/reconnect the Connector and verify `list_connections`.

## Claude Code

Use **user scope** for a personal database MCP. Claude Code stores it in `~/.claude.json` and makes it available across the user's projects. Replace the placeholder with the absolute path to the local MCP project:

```powershell
claude mcp add --scope user --transport stdio `
  --env "DB_MCP_PROJECT_ROOT=<ABSOLUTE_MCP_PROJECT_PATH>" local-database `
  -- uv run --project "<ABSOLUTE_MCP_PROJECT_PATH>" database-mcp
```

```bash
claude mcp add --scope user --transport stdio \
  --env "DB_MCP_PROJECT_ROOT=<ABSOLUTE_MCP_PROJECT_PATH>" local-database \
  -- uv run --project "<ABSOLUTE_MCP_PROJECT_PATH>" database-mcp
```

If Claude Code cannot find `uv`, use its full executable path. Project scope is available with `--scope project`; it writes `.mcp.json` to the current project and asks the user to trust/approve the server. Do not commit a machine-specific absolute MCP path or database credentials.

Run `claude mcp list` and `claude mcp get local-database` to inspect registration, then reload Claude Code and use `/mcp` to confirm tool visibility. Registration, tool visibility, a loaded connection profile, and a successful database operation are different states.

To install this Skill, copy this complete folder, including `references/`, to `~/.claude/skills/database-mcp/` (user scope) or the current project's `.claude/skills/database-mcp/` (project scope). Installing the Skill does not register or start the MCP. See the official [MCP](https://code.claude.com/docs/en/mcp) and [Skills](https://code.claude.com/docs/en/skills) guides.

## Yonyou Intelligent Delivery Platform (智能交付平台 / yonyou-bridge)

This client runs a bridge-managed Codex engine. Do not edit the generated engine config: `%APPDATA%\yonyou-bridge\codex-home\config.toml` is fully rewritten on every start (its header says so), so an entry added there is lost on the next launch. Use the user-scope MCP file instead:

- User scope: add the server to the top-level `mcpServers` object in `~/.claude.json` (on Windows `%USERPROFILE%\.claude.json`). When the bridge launches the engine it reads this file and injects each `command`/`args`/`env` entry as `[mcp_servers.<name>]`. It takes effect on the next engine launch, not in the session that is already running.
- Project scope: `<workspace>/.mcp.json` is **not** injected into the local workbench; it is only read by Claude Code and Cursor. Adding the server there does not make the database tools available in this client.
- Only STDIO entries are injected. An entry with `"type": "http"` and a `url` is skipped by the local workbench, and the server must expose a launch command instead (use a STDIO proxy if the server is HTTP-only).

Add or append this entry to `mcpServers`, keeping the existing entries:

```json
"local_database": {
  "command": "uv",
  "args": ["run", "--project", "<ABSOLUTE_MCP_PROJECT_PATH>", "database-mcp"],
  "env": {
    "DB_MCP_PROJECT_ROOT": "<ABSOLUTE_MCP_PROJECT_PATH>"
  }
}
```

Use `<ABSOLUTE_MCP_PROJECT_PATH>` for the local MCP project path. Use the full `uv` executable path when the bridge cannot resolve `uv`. Back up `~/.claude.json` before editing, preserve all other keys, and keep the JSON valid. The file is shared with Claude Code, so an entry added here is also visible there.

Restart the client (or relaunch the engine), open a new conversation, and confirm the database tools are visible. `/mcp` in the new conversation shows the server status and available tools. The Skill is discovered from the global `~/.agents/skills/database-mcp/` directory; do not copy it into each workspace.

## If the MCP does not start

- Confirm the configured project path contains `pyproject.toml` and the `database-mcp` entry point.
- Confirm `uv sync` completed and include the optional driver for the chosen database.
- Use the full `uv` executable path if the client cannot find it.
- Confirm the client's `cwd` and `DB_MCP_PROJECT_ROOT` point to the MCP project directory.
- Restart or reload the client after changing MCP config or native driver environment variables.

If the client can now see the MCP but cannot connect to a database, follow [connection guidance](connections.md) and check the database profile, OS credential store, network/VPN route, and driver setup.

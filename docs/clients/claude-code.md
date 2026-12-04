# Claude Code setup

Claude Code runs the database MCP as a local STDIO process. The MCP and database drivers run on the user's computer and use that computer's network or VPN.

## Register the MCP

For a personal database server, use **user scope**. It is stored in `~/.claude.json` and makes this local server available across the user's Claude Code projects. Replace the placeholder with the absolute path to the cloned MCP project:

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

If Claude Code cannot find `uv`, replace `uv` with its absolute executable path. This registers the MCP launcher only; it does not install PostgreSQL drivers or configure database profiles. Install the PostgreSQL extra with `uv sync --extra postgres` from the MCP project before connecting to PostgreSQL. Configure database credentials separately on this same computer.

You can use project scope when the workspace should carry the MCP entry:

```powershell
claude mcp add --scope project --transport stdio `
  --env "DB_MCP_PROJECT_ROOT=<ABSOLUTE_MCP_PROJECT_PATH>" local-database `
  -- uv run --project "<ABSOLUTE_MCP_PROJECT_PATH>" database-mcp
```

Project scope writes `.mcp.json` to the current project and Claude Code asks users to trust/approve the project server before it starts. The project path is machine-specific; do not commit an absolute path that only works on one computer or put database credentials in `.mcp.json`.

Verify the registration in a terminal:

```shell
claude mcp list
claude mcp get local-database
```

Then start or reload Claude Code and run `/mcp` to check that the database MCP tools are available. Only after tools appear should the Skill call `list_connections`. A registered entry, visible tools, a loaded profile, and a successful database operation are separate states.

## Install the Skill

The repository stores its one distributable Skill package at `.agents/skills/database-mcp/`. Claude Code does not automatically discover that directory. Copy the entire folder, including `references/`, to Claude Code's user-level Skill directory:

```powershell
$skillRoot = Join-Path $HOME ".claude\skills"
New-Item -ItemType Directory -Force $skillRoot | Out-Null
Copy-Item -Path ".agents\skills\database-mcp" -Destination $skillRoot -Recurse -Force
```

```bash
mkdir -p "$HOME/.claude/skills"
cp -R .agents/skills/database-mcp "$HOME/.claude/skills/"
```

For project-only discovery, copy the same complete folder under the workspace's `.claude/skills/database-mcp/`. Do not create a second Skill source in the MCP repository. After copying, restart or reload Claude Code and invoke `/database-mcp` or let Claude select the Skill for database work.

Installing the Skill only makes its instructions available. It does not install, register, start, or connect the MCP server.

## Official references

- [Claude Code MCP servers](https://code.claude.com/docs/en/mcp)
- [Claude Code Skills](https://code.claude.com/docs/en/skills)
- [Psycopg installation](https://www.psycopg.org/psycopg3/docs/basic/install.html)

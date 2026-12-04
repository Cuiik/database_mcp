# Installation and local connections

The server is a local Python MCP over STDIO. The client starts it on the user's computer; database traffic then uses that computer's network, including an active VPN. No database credentials or query traffic are sent to a hosted database MCP service.

## Python and package setup

Install Python 3.11 or 3.12 and [uv](https://docs.astral.sh/uv/). From the MCP project directory, install the core package and only the drivers you need:

```powershell
uv sync --extra mysql
```

```bash
uv sync --extra mysql
```

Replace `mysql` with one or more of `oracle`, `dameng`, `mysql`, `sqlserver`, and `postgres`. The test extra is `dev`. The package does not require Java. Oracle uses the Python Thin driver; Dameng uses native `dmPython`/DPI; neither requires a JDBC bridge.

### Driver-specific operating-system requirements

| Database | Python package | Additional requirement |
| --- | --- | --- |
| Oracle | `oracledb` | Thin mode is the default and does not require Oracle Client libraries. |
| Dameng | `dmPython` | A compatible DM DPI library and `DM_HOME`/library path. Official online wheels currently list Windows x64 and Linux x86_64; macOS needs a compatible vendor driver/DPI build and is not verified as a prebuilt install. This is a native-driver availability limitation, not a JDK requirement. |
| MySQL | `mysql-connector-python` | No separate client library is normally required. |
| SQL Server | `pyodbc` | Microsoft ODBC Driver 18. macOS also needs `unixODBC`; Windows needs Microsoft's ODBC driver installed. |
| PostgreSQL | `psycopg[binary]` (Psycopg 3) | Binary wheels bundle client libraries when available. If no wheel matches the platform/Python version, follow Psycopg's local-build requirements. |

Psycopg binary wheel availability depends on the operating system, architecture, and Python version. Check the [official Psycopg installation guide](https://www.psycopg.org/psycopg3/docs/basic/install.html) for current platform support and source-build requirements. This project has not live-tested every PostgreSQL server/platform combination.

After installing a driver and its native libraries, restart the MCP client so the local MCP process inherits the updated environment.

## Choose connection configuration

Each new conversation starts without a selected database connection. At the first read task in that conversation, the Skill calls `list_connections`, lists available profiles as numbered choices, and asks whether the selected profile should be the default for this conversation only or used for this task only. A conversation default stays in that conversation's context; it is never written to the user's home `AGENTS.md` or inherited by another conversation. The user may select another profile for a one-task override at any time; only an explicit request changes the current conversation default. Writes still require explicit writable-profile selection and the existing backup, preview, and confirmation flow. Whenever adding a connection, the Skill asks where that connection should be stored:

1. Profile file plus Windows Credential Manager/macOS Keychain: metadata in the local `connections.json`, password in the OS credential store.
2. Environment variables: metadata and password in private local client/OS environment settings.

Both sources can be used at once. The default `DB_MCP_CONFIG_MODE` is `both`; if a client explicitly sets it to `profile` or `environment`, that setting restricts loading to one source. Set it to `both` to load both. Aliases must be unique across the two sources. A duplicate alias stops startup instead of silently selecting one.

For option 1, run the local setup prompt in a terminal:

```powershell
uv run database-mcp configure
```

```bash
uv run database-mcp configure
```

The wizard first warns that using an existing connection name replaces its JSON metadata and OS-stored password. On a collision, choose `[1]` overwrite, `[2]` another name, or `[3]` cancel. The setup prompt lists the database-type and permission-role choices. Enter accepts the shown default or leaves an explicitly optional field blank; `:back` returns to the previous prompt and `:cancel` exits without saving. After the fields are entered, the CLI shows a summary without the password and lists `[1]` Save and enter password, `[2]` Edit a field, and `[3]` Cancel without saving. The password is requested only after confirmation, is hidden during entry, and is stored in Windows Credential Manager or macOS Keychain through `keyring`. The JSON profile is stored in the operating system's user-config directory and contains no password. The default role is `read-only`. Ctrl+C exits with a short `已退出。` message.

After saving, the CLI confirms the profile and credential-store writes. This does not test database reachability. Restart/reload the MCP process, confirm the alias with `list_connections`, then use a read-only operation such as listing schemas to verify connectivity.

For option 2, list aliases in `DB_MCP_CONNECTIONS`, and define `DB_MCP_<ALIAS>_ENGINE`, `_HOST`, `_PORT`, `_USERNAME`, `_PASSWORD`, and the applicable `_DATABASE`, `_SERVICE_NAME`, `_SCHEMA`, and `_ROLE`. Use uppercase aliases with non-alphanumeric characters replaced by underscores. Example variable names (values are placeholders):

```text
DB_MCP_CONNECTIONS=DEV
DB_MCP_DEV_ENGINE=mysql
DB_MCP_DEV_HOST=127.0.0.1
DB_MCP_DEV_PORT=3306
DB_MCP_DEV_USERNAME=reader
DB_MCP_DEV_PASSWORD=<set-in-your-local-secret-store>
DB_MCP_DEV_DATABASE=sales
DB_MCP_DEV_ROLE=read-only
```

Do not put real passwords into checked-in files or chat. Set these variables in the local client environment, OS environment, or a private environment file supported by the client. If the client has an existing explicit `DB_MCP_CONFIG_MODE=profile` or `environment`, change it to `both` to load connections from both sources. Restart/reload the client after editing connection settings.

## Open profile setup from a connected MCP

After the MCP tools are available, choose profile-file plus system credential-store setup in the Skill's numbered options. The Skill can call `open_connection_setup_terminal` to open a visible local terminal and run the existing configuration wizard using the project's registered `DB_MCP_PROJECT_ROOT` and active Python interpreter. This avoids retyping the project path and `uv` command. The user still completes the wizard and enters the password through hidden input. For environment-variable setup, the Skill continues with private OS/client environment guidance. If the MCP is not available or terminal launch fails, use the manual command below from a visible terminal.

## Logs and backups

Execution logs are written to `<MCP project>/logs/database-mcp/` as daily JSONL and retained for six months. Set `DB_MCP_PROJECT_ROOT` to the MCP project directory if the client cannot set its working directory. The clients below set this explicitly.

Before each write, the Skill asks for a backup directory outside the MCP project, such as `<business-project>/database-backups`, or a different user-selected path. Backups are JSONL, contain typed values and metadata, and are never auto-cleaned. A backup error blocks the write.

## Run manually

From the MCP project root, start the STDIO process with:

```powershell
uv run database-mcp
```

```bash
uv run database-mcp
```

The process is normally started and managed by Codex, Cursor, WorkBuddy, Claude Code, or the locally verified Yonyou Intelligent Delivery Platform setup using a local STDIO configuration. Do not run it in a hosted workspace if the database is reachable only from the user's computer or VPN.

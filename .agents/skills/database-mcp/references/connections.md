# Connections and platform setup

Read this reference when the user needs a new connection, changes credential configuration, or asks about database driver/platform requirements.

## Connection selection and configuration

An MCP client entry only registers the local server; it does not configure a database. The server can start with no database profiles. Tool visibility means the MCP server is available, while `list_connections` only reports profiles loaded at server startup and does not test whether a database is reachable.

At the start of every database task, call `list_connections`. A new conversation always starts without a selected alias. Never read or write a persistent query alias in the user's home `~/AGENTS.md`, and never inherit a binding from another conversation.

For the first read task in a conversation, list loaded aliases with engine and role as numbered choices, include a numbered **Configure a new connection** choice, and ask the user to choose the connection scope:

1. **This conversation only.** Reuse the selected alias for later reads in this conversation, keeping the binding only in the current conversation context.
2. **This task only.** Do not set a conversation default; ask again at the next database task.

The user may select a profile and scope together (for example, “connection 2, scope 1”). An exact profile named for one task is a one-task choice unless the user explicitly sets or changes the default for this conversation. During a conversation, using another named profile for one task does not change its default. Before each task, confirm that any conversation-bound alias still appears in `list_connections`; if absent, ask the user to choose again and do not silently fall back.

Conversation scoping is workflow separation only: every profile loaded by the local MCP remains selectable in every conversation. It does not enforce database permissions. The conversation default applies only to reads. For writes, ask the user to select or explicitly confirm a writable profile and follow all existing backup, preview, and confirmation requirements. Never show passwords or credential-store contents.

If `list_connections` returns no profiles, state that no database connection is configured. Offer these next steps as explicit numbered choices and wait:

1. **Configure a connection now.** Then ask the user to choose one of the two methods below.
2. **Finish MCP setup and configure a database later.** The MCP tools may be visible, but database operations cannot run without a profile.

### Choose where to store each new connection

Every time the user chooses **Configure a new connection**, show both numbered choices below and wait for a selection. Ask again for each newly created connection; do not infer the destination from an earlier connection.

1. **Profile file + system credential store (recommended).** Connection metadata goes in the user's local `connections.json`; the password goes in Windows Credential Manager or macOS Keychain. Run `uv run database-mcp configure` from the MCP project directory in a local interactive terminal. It prompts for the connection name, database type, host, port, username, role, and database/service/schema metadata. Each prompt explains whether Enter uses a default or leaves an optional field empty; `:back` returns to the previous field and `:cancel` exits without saving. The password-free summary offers `[1]` save, `[2]` edit a field, or `[3]` cancel. The hidden password prompt appears only after save is confirmed. Do not ask for the password in chat or run this interactive command without a user-visible terminal. At startup the CLI warns that a same-name save replaces both the profile and its stored password. On a collision it offers `[1]` overwrite, `[2]` use another name, or `[3]` cancel. Use another name to preserve the existing connection.
2. **Environment variables.** Connection metadata and password are set in the user's private local OS/client environment, or a private environment file supported by the client. Define `DB_MCP_CONNECTIONS` with the alias and `DB_MCP_<ALIAS>_ENGINE`, `_HOST`, `_PORT`, `_USERNAME`, `_PASSWORD`, plus applicable `_DATABASE`, `_SERVICE_NAME`, `_SCHEMA`, and `_ROLE`. Use uppercase aliases with non-alphanumeric characters replaced by underscores. Never put password values in chat, a checked-in project file, or a shared connector package.

Before saving a new connection, compare its alias with the aliases already returned by `list_connections`; choose a unique name if it is already in use. A profile-file alias collision is confirmed explicitly by the CLI because it replaces the stored profile and password.

The two sources can be used at the same time, so a profile-file connection and an environment-variable connection do not require re-entering each other's details. The default mode is combined (`both`). If the client already sets `DB_MCP_CONFIG_MODE=profile` or `environment`, that explicit setting loads only one source; change it to `both` to use both. Connection aliases must be unique across the sources. If the same alias appears in both, startup fails with a duplicate-alias error; rename one rather than relying on source precedence.

After the user finishes either method, restart/reload the MCP process so its startup-loaded profile/environment is refreshed. Call `list_connections` and verify the alias is present. This confirms a profile loaded, not that the database is reachable. The CLI success message also confirms only that profile metadata and the OS-stored secret were saved; it must explicitly say reachability is untested and provide the next steps. For an explicit connection setup/verification request, perform a read-only metadata operation such as `list_schemas`; otherwise, the user's requested database operation is the connectivity check. Claim database reachability only after such an operation succeeds.

If the user accidentally accepts an empty optional value or enters a wrong value, explain `:back` or the review-step edit choice. Do not immediately tell them to cancel and re-enter all fields.

The supported roles are `read-only` and `read-write`. Use a read-only profile by default. A requested write requires the user to choose a writable profile; recommend that the database account itself also has least-privilege permissions.

If a connection profile has a default schema, use it when a tool request omits schema. Otherwise ask the user to choose a schema. Prefer exact schema/table names returned by metadata tools, especially for Oracle and Dameng where identifier case can matter.

## Local server and client setup

The MCP is a local Python STDIO process, so database access uses the user's computer and active VPN route. Python 3.11 or 3.12 is required. To register the MCP or make the Skill available in Codex, Cursor, WorkBuddy, Claude Code, or the Yonyou Intelligent Delivery Platform, read [agent-client setup guidance](clients.md). Do not put database passwords in checked-in client files. Registering this local process does not require database information and does not mean a database connection has been configured.

## Driver notes

Install only the driver for the selected database:

| Database | Python driver | Native requirement |
| --- | --- | --- |
| Oracle | `oracledb` Thin mode | Oracle Client is not needed in Thin mode. |
| Dameng | `dmPython` | Compatible DM DPI runtime and `DM_HOME`/library path. This is the native Python driver and does not need JDK/JDBC. The current official online install guide lists `win_amd64` and `x86_64` packages but no macOS wheel; on Mac, require a compatible vendor `dmPython`/DPI build and do not promise a prebuilt install. |
| MySQL | `mysql-connector-python` | No separate native client is normally required. |
| SQL Server | `pyodbc` | Microsoft ODBC Driver 18; macOS also needs `unixODBC`. |
| PostgreSQL (`postgres`) | `psycopg[binary]` (Psycopg 3) | Default port is `5432`; database name is required. Binary wheels bundle client libraries when available. Check Psycopg's [installation guide](https://www.psycopg.org/psycopg3/docs/basic/install.html) for current Python/platform wheel coverage and source-build requirements. |

After changing native driver installation or environment variables, restart the client so the MCP inherits the updated environment.

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from .audit import AuditLogger
from .bridge_context import has_bridge_ancestor
from .changes import ChangeManager
from .config import load_connections
from .drivers import connect_database
from .queries import DEFAULT_SCHEMA_PAGE_SIZE, MAX_SCHEMA_PAGE_SIZE
from .service import DatabaseService
from .terminal import open_connection_setup_terminal as launch_connection_setup_terminal


SERVER_INSTRUCTIONS = """Local database MCP. At the start of each database task call list_connections. Within the current conversation, if a read alias has been selected and remains loaded, reuse it without asking again; a new conversation begins unbound and must ask which saved connection to use or guide the user to configure one. An explicitly named different alias for one task is a one-task override; change the conversation default only when the user explicitly asks. Never persist or inherit a read alias across conversations. This is workflow separation, not database authorization; all loaded profiles remain selectable. Prefer schema/table tools for simple inspection and use query_readonly only for complex reads. If the user supplies an exact schema and table, use those identifiers directly instead of requiring list_schemas first. Report list_schemas total_count, page, returned_count, and has_more; do not fetch every page unless the user asks for the full list. Treat list_schemas as discovery only; absence from its rows is not proof that a named schema is nonexistent. Check the truncated field on metadata and query results, including the per-section truncated map on describe_table, and describe truncated results as partial. When the user chooses profile-file plus system credential-store setup, use open_connection_setup_terminal to launch the visible local wizard; never call it before that choice or for environment-variable setup. For every write, collect the target, structured conditions/values, and a backup directory outside the MCP project; ask for that directory each time unless the user chose to reuse it in this session. Call a prepare tool first, show the target, operation, match/insert counts, sample, and exact backup path, then wait for the user's explicit confirmation before calling execute_prepared_change with the returned phrase. A ticket applies only to that exact prepared group. Never invent raw UPDATE, INSERT, or DDL requests. No delete operation is available."""


SERVER_INSTRUCTIONS += (
    " For Dameng operational inspection use inspect_dameng with only the requested scopes. "
    "Report failed or truncated checks explicitly and do not infer a healthy instance from missing results. "
    "The tool reads runtime parameters and cannot modify them. For exact Dameng view or sequence "
    "metadata use describe_dameng_object. A missing catalog match means no object was visible to the connection."
)


def _bridge_readonly_enabled() -> bool:
    home = os.environ.get("CODEX_HOME", "").replace("\\", "/").lower().rstrip("/")
    bridge_home = home.endswith("/yonyou-bridge/codex-home") or "/yonyou-bridge/codex-home-sessions/" in home
    return os.environ.get("DB_MCP_BRIDGE_READONLY") == "1" and (bridge_home or has_bridge_ancestor())


class _BridgeReadOnlyAudit:
    """The explicitly opted-in bridge serves reads without writing local SQL logs."""

    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root

    def log_statement(self, **kwargs: Any) -> None:
        pass


def create_server(
    database: DatabaseService | None = None,
    changes: ChangeManager | None = None,
) -> FastMCP:
    root = Path(os.environ.get("DB_MCP_PROJECT_ROOT", Path.cwd())).expanduser().resolve()
    bridge_readonly = _bridge_readonly_enabled()
    if database is None:
        audit = _BridgeReadOnlyAudit(root) if bridge_readonly else AuditLogger(root)
        database = DatabaseService(load_connections(), audit, connect_database)
    if changes is None:
        changes = ChangeManager(database)

    instructions = ("This bridge connection exposes read-only database tools. Write and setup tools are unavailable."
                    if bridge_readonly else SERVER_INSTRUCTIONS)
    server = FastMCP("local-database-mcp", instructions=instructions)

    @server.tool(description="List configured named database connections. Does not display credentials.")
    def list_connections() -> list[dict[str, str]]:
        return database.list_connections()

    @server.tool(
        description=(
            f"List visible business schemas using stable pages (default {DEFAULT_SCHEMA_PAGE_SIZE}, "
            f"maximum {MAX_SCHEMA_PAGE_SIZE}). "
            "Returns columns, rows, total_count, page, page_size, returned_count, has_more, "
            "and the fetch-layer truncated flag. Dameng schemas are read from SYS.SYSOBJECTS. "
            "Absence from this discovery list does not prove that a named schema does not exist."
        )
    )
    def list_schemas(
        connection_alias: str,
        page: int = 1,
        page_size: int = DEFAULT_SCHEMA_PAGE_SIZE,
    ) -> dict[str, Any]:
        return database.list_schemas(connection_alias, page, page_size)

    @server.tool(
        description=(
            "Open the local interactive profile configuration wizard in a visible native terminal. "
            "Call only after the user chooses profile-file plus system credential-store setup; "
            "this tool accepts no command, path, connection fields, or credentials."
        )
    )
    def open_connection_setup_terminal() -> dict[str, str]:
        return launch_connection_setup_terminal(root)

    @server.tool(
        description=(
            "List base tables in a selected schema; returns columns, rows, and a truncated flag. "
            "Use an exact schema directly; a prior list_schemas call is not required."
        )
    )
    def list_tables(connection_alias: str, schema: str | None = None) -> dict[str, Any]:
        return database.list_tables(connection_alias, schema)

    @server.tool(
        description=(
            "Describe columns, primary/foreign keys, and indexes for one table. "
            "Returns a truncated flag for each metadata section. An exact schema and table "
            "can be described directly without listing schemas first."
        )
    )
    def describe_table(
        connection_alias: str,
        table: str,
        schema: str | None = None,
    ) -> dict[str, Any]:
        return database.describe_table(connection_alias, schema, table)

    @server.tool(
        description=(
            "Read a page of SELECT * from one table. Defaults to 100 rows; maximum 1000 rows per call, "
            "and reports when the tool result itself is truncated. An exact schema and table "
            "can be read directly without listing schemas first."
        )
    )
    def select_table(
        connection_alias: str,
        table: str,
        schema: str | None = None,
        page: int = 1,
        page_size: int = 100,
    ) -> dict[str, Any]:
        return database.select_table(connection_alias, table, schema, page, page_size)

    @server.tool(description="Run one validated read-only SELECT or WITH ... SELECT query; supports native bind parameters and returns at most 1000 rows.")
    def query_readonly(
        connection_alias: str,
        sql: str,
        parameters: list[Any] | dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return database.query_readonly(connection_alias, sql, parameters)

    @server.tool(description=(
        "Inspect a Dameng connection using fixed read-only checks. Scopes are basic, space, session, "
        "lock, performance, parameter, or all. Defaults to basic. An optional exact parameter_name "
        "requires the parameter scope. Reports per-check failures and truncation; never changes parameters."
    ))
    def inspect_dameng(
        connection_alias: str, scopes: list[str] | None = None, parameter_name: str | None = None
    ) -> dict[str, Any]:
        return database.inspect_dameng(connection_alias, scopes, parameter_name)

    @server.tool(description=(
        "Describe an exact Dameng catalog object using bound schema and object names. "
        "Returns visible object status and applicable columns, statistics, or sequence metadata. "
        "Use describe_table for table keys and indexes."
    ))
    def describe_dameng_object(connection_alias: str, schema: str, object_name: str) -> dict[str, Any]:
        return database.describe_dameng_object(connection_alias, schema, object_name)

    @server.tool(description="Prepare a single or batch UPDATE with structured assignments and WHERE conditions; backs up matched rows before preview.")
    def prepare_update(
        connection_alias: str,
        table: str,
        changes: list[dict[str, Any]],
        backup_directory: str,
        schema: str | None = None,
    ) -> dict[str, Any]:
        return changes_manager.prepare_update(connection_alias, schema, table, changes, backup_directory)

    @server.tool(description="Prepare a single or batch INSERT with structured row data; checks unique keys and backs up matches or the full table before preview.")
    def prepare_insert(
        connection_alias: str,
        table: str,
        rows: list[dict[str, Any]],
        backup_directory: str,
        schema: str | None = None,
        backup_entire_table: bool = False,
    ) -> dict[str, Any]:
        return changes_manager.prepare_insert(
            connection_alias, schema, table, rows, backup_directory, backup_entire_table
        )

    @server.tool(description="Prepare one structured DDL operation: create table, add/modify column, or create index. Raw DDL is not accepted.")
    def prepare_ddl(
        connection_alias: str,
        table: str,
        operation: str,
        definition: dict[str, Any],
        backup_directory: str,
        schema: str | None = None,
    ) -> dict[str, Any]:
        return changes_manager.prepare_ddl(
            connection_alias, schema, table, operation, definition, backup_directory
        )

    @server.tool(description="Execute one prepared change ticket after the user explicitly confirms its exact confirmation phrase.")
    def execute_prepared_change(ticket_id: str, confirmation: str) -> dict[str, Any]:
        return changes_manager.execute_prepared(ticket_id, confirmation)

    if bridge_readonly:
        for name in ("open_connection_setup_terminal", "prepare_update", "prepare_insert", "prepare_ddl", "execute_prepared_change"):
            server.remove_tool(name)
    changes_manager = changes
    return server

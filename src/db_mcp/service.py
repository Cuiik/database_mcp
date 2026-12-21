from __future__ import annotations

import time
from typing import Any, Callable, Sequence

from .audit import AuditLogger
from .config import ConnectionProfile
from .dameng_inspection import IDENTITY_SQL, OBJECT_SECTIONS, OBJECT_SQL, inspection_checks
from .queries import (
    DEFAULT_SCHEMA_PAGE_SIZE,
    MAX_SCHEMA_PAGE_SIZE,
    QueryError,
    compile_table_page,
    describe_queries,
    fetch_result,
    quote_identifier,
    rows_as_dicts,
    schema_count_query,
    schema_query,
    table_exists_query,
    table_query,
    unique_key_query,
)
from .sql_validation import QueryRejected, validate_read_query


class DatabaseOperationError(RuntimeError):
    """Raised when a database operation fails without exposing driver secrets."""


class DatabaseService:
    def __init__(
        self,
        profiles: Sequence[ConnectionProfile],
        audit: AuditLogger,
        connection_factory: Callable[[ConnectionProfile], Any],
    ) -> None:
        self._profiles = {profile.name: profile for profile in profiles}
        self._audit = audit
        self._connection_factory = connection_factory

    def list_connections(self) -> list[dict[str, str]]:
        return [
            {"name": item.name, "engine": item.engine, "role": item.role}
            for item in self._profiles.values()
        ]

    def _profile(self, alias: str) -> ConnectionProfile:
        try:
            return self._profiles[alias]
        except KeyError as exc:
            raise QueryError(f"Unknown connection alias: {alias}") from exc

    def _resolve_schema(self, alias: str, schema: str | None) -> str:
        if isinstance(schema, str) and schema.strip():
            return schema.strip()
        profile = self._profile(alias)
        if profile.schema:
            return profile.schema
        raise QueryError("A schema is required; provide it or set a default in the connection profile.")

    def _execute(
        self,
        alias: str,
        statement_type: str,
        sql: str,
        parameters: Any = None,
        fetch: bool = True,
        max_rows: int = 1000,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        profile: ConnectionProfile | None = None
        try:
            profile = self._profile(alias)
            self._audit.log_statement(
                connection_alias=alias,
                statement_type=statement_type,
                sql=sql,
                status="started",
                bind_parameters=parameters,
            )
        except Exception:
            if profile is None:
                self._audit.log_statement(
                    connection_alias=alias,
                    statement_type=statement_type,
                    sql=sql,
                    status="rejected",
                    reason="unknown connection alias",
                    bind_parameters=parameters,
                )
            raise

        connection = None
        cursor = None
        try:
            connection = self._connection_factory(profile)
            cursor = connection.cursor()
            if parameters is None or parameters == () or parameters == {}:
                cursor.execute(sql)
            else:
                cursor.execute(sql, parameters)
            result = fetch_result(cursor, max_rows) if fetch else {"rows": [], "columns": []}
            duration_ms = round((time.perf_counter() - started) * 1000)
            self._audit.log_statement(
                connection_alias=alias,
                statement_type=statement_type,
                sql=sql,
                status="completed",
                duration_ms=duration_ms,
                row_count=len(result.get("rows", [])) if fetch else getattr(cursor, "rowcount", None),
                bind_parameters=parameters,
            )
            return result
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000)
            self._audit.log_statement(
                connection_alias=alias,
                statement_type=statement_type,
                sql=sql,
                status="failed",
                reason=type(exc).__name__,
                duration_ms=duration_ms,
                bind_parameters=parameters,
            )
            raise DatabaseOperationError(
                f"Database operation failed ({type(exc).__name__})."
            ) from exc
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass

    def fetch_all(self, alias: str, statement_type: str, sql: str, parameters: Any = None) -> list[dict[str, Any]]:
        """Fetch an unbounded internal result, used only for required write backups."""
        profile = self._profile(alias)
        started = time.perf_counter()
        self._audit.log_statement(
            connection_alias=alias,
            statement_type=statement_type,
            sql=sql,
            status="started",
            bind_parameters=parameters,
        )
        connection = None
        cursor = None
        try:
            connection = self._connection_factory(profile)
            cursor = connection.cursor()
            if parameters is None or parameters == () or parameters == {}:
                cursor.execute(sql)
            else:
                cursor.execute(sql, parameters)
            rows = cursor.fetchall()
            result = rows_as_dicts(rows, cursor.description or [])
            self._audit.log_statement(
                connection_alias=alias,
                statement_type=statement_type,
                sql=sql,
                status="completed",
                duration_ms=round((time.perf_counter() - started) * 1000),
                row_count=len(result),
                bind_parameters=parameters,
            )
            return result
        except Exception as exc:
            self._audit.log_statement(
                connection_alias=alias,
                statement_type=statement_type,
                sql=sql,
                status="failed",
                reason=type(exc).__name__,
                duration_ms=round((time.perf_counter() - started) * 1000),
                bind_parameters=parameters,
            )
            raise DatabaseOperationError(f"Database operation failed ({type(exc).__name__}).") from exc
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass

    def unique_keys(self, alias: str, schema: str, table: str) -> list[list[str]]:
        profile = self._profile(alias)
        sql = unique_key_query(profile.engine)
        params: Any = {"schema": schema, "table": table} if profile.engine == "oracle" else (schema, table)
        rows = self._execute(alias, "CHECK_UNIQUE_KEYS", sql, params, max_rows=1000)["rows"]
        if not rows:
            return []
        names = {key.lower(): key for key in rows[0]}
        grouped: dict[str, list[tuple[int, str]]] = {}
        for row in rows:
            key_name = row[names["constraint_name"]]
            column_name = row[names["column_name"]]
            position = row[names["ordinal_position"]]
            grouped.setdefault(str(key_name), []).append((int(position), str(column_name)))
        return [[column for _, column in sorted(columns)] for columns in grouped.values()]

    def table_exists(self, alias: str, schema: str, table: str) -> bool:
        profile = self._profile(alias)
        sql = table_exists_query(profile.engine)
        if profile.engine == "oracle":
            params: Any = {"schema": schema, "table": table}
        elif profile.engine == "postgres":
            params = (schema, table, schema, table)
        else:
            params = (schema, table)
        return bool(self._execute(alias, "CHECK_TABLE_EXISTS", sql, params, max_rows=1)["rows"])

    def query_readonly(self, alias: str, sql: str, parameters: Any = None) -> dict[str, Any]:
        try:
            profile = self._profile(alias)
            validated = validate_read_query(sql, profile.engine)
        except (QueryRejected, QueryError) as exc:
            self._audit.log_statement(
                connection_alias=alias,
                statement_type="QUERY_READONLY",
                sql=sql,
                status="rejected",
                reason=str(exc),
                bind_parameters=parameters,
            )
            raise
        return self._execute(alias, "QUERY_READONLY", validated, parameters, max_rows=1000)

    def inspect_dameng(
        self, alias: str, scopes: list[str] | None = None, parameter_name: str | None = None
    ) -> dict[str, Any]:
        if self._profile(alias).engine != "dameng":
            raise QueryError("Dameng inspection requires a Dameng connection.")
        selected, checks = inspection_checks(scopes, parameter_name)
        identity = self._execute(alias, "DAMENG_IDENTITY", IDENTITY_SQL, max_rows=1)
        results = []
        for scope, name, sql, parameters in checks:
            try:
                result = self._execute(alias, f"DAMENG_INSPECT_{name.upper()}", sql, parameters, max_rows=200)
                results.append({"scope": scope, "name": name, "status": "ok", **result})
            except DatabaseOperationError as exc:
                results.append({"scope": scope, "name": name, "status": "failed", "error": str(exc)})
        return {"scopes": selected, "identity": identity, "checks": results}

    def describe_dameng_object(self, alias: str, schema: str, object_name: str) -> dict[str, Any]:
        if self._profile(alias).engine != "dameng":
            raise QueryError("Dameng object description requires a Dameng connection.")
        if any(not isinstance(value, str) or not value.strip() or "\x00" in value for value in (schema, object_name)):
            raise QueryError("An exact schema and object name are required.")
        parameters = (schema, object_name)
        objects = self._execute(alias, "DAMENG_OBJECTS", OBJECT_SQL, parameters)
        types = {
            str(value).upper()
            for row in objects["rows"]
            for key, value in row.items()
            if key.upper() == "OBJECT_TYPE"
        }
        sections = {}
        names = []
        if types & {"TABLE", "VIEW"}:
            names.append("columns")
        if "TABLE" in types:
            names.append("statistics")
        if "SEQUENCE" in types:
            names.append("sequence")
        for name in names:
            try:
                result = self._execute(alias, f"DAMENG_OBJECT_{name.upper()}", OBJECT_SECTIONS[name], parameters)
                sections[name] = {"status": "ok", **result}
            except DatabaseOperationError as exc:
                sections[name] = {"status": "failed", "error": str(exc)}
        return {"schema": schema, "object_name": object_name, "found": bool(objects["rows"]),
                "objects": objects, "sections": sections}

    def list_schemas(
        self,
        alias: str,
        page: int = 1,
        page_size: int = DEFAULT_SCHEMA_PAGE_SIZE,
    ) -> dict[str, Any]:
        profile = self._profile(alias)
        sql, parameters = schema_query(profile.engine, page, page_size)
        page_size = min(page_size, MAX_SCHEMA_PAGE_SIZE)
        count_sql, count_parameters = schema_count_query(profile.engine)
        count_result = self._execute(
            alias, "LIST_SCHEMAS_COUNT", count_sql, count_parameters, max_rows=1
        )
        total_count = int(next(iter(count_result["rows"][0].values())))
        result = self._execute(
            alias, "LIST_SCHEMAS", sql, parameters, max_rows=page_size + 1
        )
        schema_rows = result["rows"]
        has_more = result["truncated"] or len(schema_rows) > page_size
        result["rows"] = schema_rows[:page_size]
        returned_count = len(result["rows"])
        result.update(
            total_count=total_count,
            page=page,
            page_size=page_size,
            returned_count=returned_count,
            has_more=has_more,
        )
        return result

    def list_tables(self, alias: str, schema: str | None = None) -> dict[str, Any]:
        profile = self._profile(alias)
        schema = self._resolve_schema(alias, schema)
        sql = table_query(profile.engine)
        if profile.engine == "oracle":
            parameters: Any = {"schema": schema}
        elif profile.engine == "mysql":
            parameters = (schema,)
        else:
            parameters = (schema,)
        return self._execute(alias, "LIST_TABLES", sql, parameters, max_rows=1000)

    def describe_table(self, alias: str, schema: str | None, table: str) -> dict[str, Any]:
        profile = self._profile(alias)
        schema = self._resolve_schema(alias, schema)
        # Validate identifiers even though they are bound in the metadata queries.
        quote_identifier(schema, profile.engine)
        quote_identifier(table, profile.engine)
        queries = describe_queries(profile.engine)
        result: dict[str, Any] = {"truncated": {}}
        for section, sql in queries.items():
            if profile.engine == "oracle":
                params: Any = {"schema": schema, "table": table}
            else:
                params = (schema, table)
            section_result = self._execute(
                alias, f"DESCRIBE_{section.upper()}", sql, params, max_rows=1000
            )
            result[section] = section_result["rows"]
            result["truncated"][section] = section_result["truncated"]
        if not result["columns"]:
            raise QueryError(f"Table '{schema}.{table}' was not found or is not visible.")
        result["schema"] = schema
        result["table"] = table
        return result

    def select_table(
        self,
        alias: str,
        table: str,
        schema: str | None = None,
        page: int = 1,
        page_size: int = 100,
    ) -> dict[str, Any]:
        profile = self._profile(alias)
        effective_schema = self._resolve_schema(alias, schema)
        sql, parameters = compile_table_page(effective_schema, table, profile.engine, page, page_size)
        result = self._execute(alias, "SELECT_TABLE", sql, parameters, max_rows=1000)
        result["page"] = page
        result["page_size"] = min(page_size, 1000)
        return result

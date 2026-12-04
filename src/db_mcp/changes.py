from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from .backups import _encode_value, write_jsonl_backup
from .config import require_write
from .conditions import compile_where
from .queries import (
    QueryError,
    describe_queries,
    quote_identifier,
    rows_as_dicts,
    table_exists_query,
)
from .service import DatabaseOperationError, DatabaseService
from .writes import (
    WriteValidationError,
    compile_add_or_modify_column,
    compile_create_index,
    compile_create_table,
    compile_insert,
    compile_update,
)


class ConfirmationRequired(ValueError):
    """Raised when an execution call lacks the exact prepared confirmation phrase."""


class StaleChangeError(ValueError):
    """Raised when preflight data changed after a write was prepared."""


class BackupRequiredError(RuntimeError):
    """Raised when a required user-managed backup cannot be written."""


class ChangeManager:
    def __init__(self, database: DatabaseService) -> None:
        self._database = database
        self._tickets: dict[str, dict[str, Any]] = {}

    def _reject(self, alias: str, statement_type: str, request: Any, reason: Exception) -> None:
        self._database._audit.log_statement(
            connection_alias=alias,
            statement_type=statement_type,
            sql=json.dumps(self._redact_request(request), ensure_ascii=False, default=_encode_value),
            status="rejected",
            reason=str(reason),
        )

    @classmethod
    def _redact_request(cls, value: Any, key: str | None = None) -> Any:
        if key in {"value", "rows", "assignments", "default"}:
            if key == "assignments" and isinstance(value, Mapping):
                return {column: "<redacted>" for column in value}
            if key == "rows" and isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
                return [
                    {column: "<redacted>" for column in row} if isinstance(row, Mapping) else "<redacted>"
                    for row in value
                ]
            return "<redacted>"
        if isinstance(value, Mapping):
            return {str(k): cls._redact_request(v, str(k)) for k, v in value.items()}
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            return [cls._redact_request(item) for item in value]
        return value

    def _profile(self, alias: str):
        profile = self._database._profile(alias)
        require_write(profile)
        return profile

    def _backup_directory(self, backup_directory: str | Path) -> Path:
        if not isinstance(backup_directory, (str, Path)) or not str(backup_directory).strip():
            raise BackupRequiredError("A backup directory must be explicitly provided for every write.")
        path = Path(backup_directory).expanduser().resolve()
        mcp_root = self._database._audit.project_root.resolve()
        if path == mcp_root or mcp_root in path.parents:
            raise BackupRequiredError("Backup directory must be outside the MCP project.")
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise BackupRequiredError("Could not create the requested backup directory.") from exc
        if not path.is_dir():
            raise BackupRequiredError("The requested backup path must be a directory.")
        return path

    @staticmethod
    def _safe_part(value: str) -> str:
        return re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._-") or "item"

    def _write_backup(
        self,
        alias: str,
        backup_directory: str | Path,
        operation: str,
        schema: str | None,
        table: str,
        metadata: Mapping[str, Any],
        rows: Sequence[Mapping[str, Any]],
        ticket_id: str,
    ) -> str:
        profile = self._database._profile(alias)
        directory = self._backup_directory(backup_directory)
        now = datetime.now().astimezone()
        filename = (
            f"database-mcp-{self._safe_part(operation)}-{self._safe_part(alias)}-"
            f"{self._safe_part(schema)}-{self._safe_part(table)}-"
            f"{now.strftime('%Y%m%dT%H%M%S%z')}-{ticket_id[:8]}.jsonl"
        )
        path = directory / filename
        manifest = {
            "created_at": now.isoformat(),
            "connection_alias": alias,
            "engine": profile.engine,
            "database": profile.database or profile.service_name,
            "schema": schema,
            "table": table,
            "operation": operation,
            **dict(metadata),
        }
        try:
            write_jsonl_backup(path, manifest, rows)
        except (OSError, TypeError, ValueError) as exc:
            path.unlink(missing_ok=True)
            raise BackupRequiredError(
                "The required backup could not be completed; the write was blocked."
            ) from exc
        return str(path)

    @staticmethod
    def _signature(rows: Sequence[Mapping[str, Any]]) -> list[str]:
        return sorted(
            json.dumps(row, sort_keys=True, ensure_ascii=False, default=_encode_value)
            for row in rows
        )

    def _where_select(self, engine: str, schema: str, table: str, where: Any) -> tuple[str, Any]:
        target = quote_identifier(schema, engine) + "." + quote_identifier(table, engine)
        where_sql, params = compile_where(where, engine)
        return f"SELECT * FROM {target} {where_sql}", params

    def prepare_update(
        self,
        alias: str,
        schema: str,
        table: str,
        changes: Sequence[Mapping[str, Any]],
        backup_directory: str,
    ) -> dict[str, Any]:
        request = {"schema": schema, "table": table, "changes": changes}
        try:
            profile = self._profile(alias)
            schema = schema.strip() if isinstance(schema, str) and schema.strip() else profile.schema
            if not schema or not isinstance(changes, Sequence) or isinstance(changes, (str, bytes)) or not changes:
                raise WriteValidationError("A schema and at least one structured update are required.")
            statements: list[tuple[str, Any]] = []
            checks: list[dict[str, Any]] = []
            backup_rows: list[dict[str, Any]] = []
            expected_counts: list[int] = []
            for change in changes:
                if not isinstance(change, Mapping) or set(change) != {"assignments", "where"}:
                    raise WriteValidationError("Each update requires assignments and a structured where condition.")
                sql, parameters = compile_update(
                    profile.engine, schema, table, change["assignments"], change["where"]
                )
                select_sql, select_params = self._where_select(
                    profile.engine, schema, table, change["where"]
                )
                rows = self._database.fetch_all(alias, "UPDATE_PREFLIGHT", select_sql, select_params)
                statements.append((sql, parameters))
                expected_counts.append(len(rows))
                checks.append({"sql": select_sql, "parameters": select_params, "signature": self._signature(rows)})
                backup_rows.extend(rows)
            if not backup_rows:
                raise WriteValidationError("The update matched no rows; no change was prepared.")
            ticket_id = uuid.uuid4().hex[:12]
            backup_path = self._write_backup(
                alias, backup_directory, "update", schema, table,
                {"matched_count": len(backup_rows), "changes": list(changes)},
                backup_rows, ticket_id,
            )
            ticket = self._make_ticket(
                ticket_id, alias, "update", schema, table, statements, checks, backup_path,
                {
                    "target": f"{schema}.{table}",
                    "changes": list(changes),
                    "matched_count": len(backup_rows),
                    "expected_counts": expected_counts,
                    "sample": backup_rows[:5],
                },
            )
            self._log_prepared_statements(ticket)
            return self._preview(ticket)
        except Exception as exc:
            if isinstance(exc, (WriteValidationError, QueryError, BackupRequiredError, ValueError)):
                self._reject(alias, "PREPARE_UPDATE", request, exc)
            raise

    def prepare_insert(
        self,
        alias: str,
        schema: str | None,
        table: str,
        rows: Sequence[Mapping[str, Any]],
        backup_directory: str,
        backup_entire_table: bool = False,
    ) -> dict[str, Any]:
        request = {"schema": schema, "table": table, "rows": rows}
        try:
            profile = self._profile(alias)
            schema = schema.strip() if isinstance(schema, str) and schema.strip() else profile.schema
            if not isinstance(backup_entire_table, bool):
                raise WriteValidationError("backup_entire_table must be a boolean value.")
            if not schema or not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or not rows:
                raise WriteValidationError("A schema and at least one structured row are required.")
            if any(not isinstance(row, Mapping) or not row for row in rows):
                raise WriteValidationError("Each inserted row must contain column values.")
            columns = set(rows[0])
            if any(set(row) != columns for row in rows):
                raise WriteValidationError("All rows in a batch must contain the same columns.")

            structure = self._database.describe_table(alias, schema, table)
            known_columns = {
                str(column.get("COLUMN_NAME", column.get("column_name", ""))).lower()
                for column in structure["columns"]
            }
            if any(str(column).lower() not in known_columns for column in columns):
                raise WriteValidationError("Every inserted column must exist in the target table.")

            keys = self._database.unique_keys(alias, schema, table)
            checks: list[dict[str, Any]] = []
            existing_rows: list[dict[str, Any]] = []
            conflict_details: list[dict[str, Any]] = []
            seen_candidates: set[str] = set()
            usable_for_all_rows = True
            for row_index, row in enumerate(rows):
                row_has_key = False
                for key_columns in keys:
                    if any(column not in row or row[column] is None for column in key_columns):
                        continue
                    row_has_key = True
                    values = [row[column] for column in key_columns]
                    candidate = json.dumps([key_columns, values], sort_keys=True, default=_encode_value)
                    if candidate in seen_candidates:
                        conflict_details.append({"row": row_index + 1, "key_columns": key_columns, "reason": "duplicate in proposed batch"})
                    seen_candidates.add(candidate)
                    where = {
                        "op": "and",
                        "conditions": [
                            {"column": column, "operator": "=", "value": row[column]}
                            for column in key_columns
                        ],
                    }
                    select_sql, params = self._where_select(profile.engine, schema, table, where)
                    matches = self._database.fetch_all(alias, "INSERT_CONFLICT_PREFLIGHT", select_sql, params)
                    checks.append({"sql": select_sql, "parameters": params, "must_be_empty": True})
                    if matches:
                        existing_rows.extend(matches)
                        conflict_details.append({"row": row_index + 1, "key_columns": key_columns, "reason": "existing key match"})
                if not row_has_key:
                    usable_for_all_rows = False

            if (not keys or not usable_for_all_rows) and not backup_entire_table:
                self._database._audit.log_statement(
                    connection_alias=alias,
                    statement_type="PREPARE_INSERT",
                    sql=json.dumps(self._redact_request(request), ensure_ascii=False, default=_encode_value),
                    status="awaiting_user_input",
                    reason="No usable unique key; ask whether to back up the entire destination table.",
                )
                return {
                    "status": "requires_full_table_backup_choice",
                    "message": "没有可用于所有待插入行的主键或唯一键。是否先备份整个目标表？如同意，请再次提交并设置 backup_entire_table=true。",
                }

            if not keys or not usable_for_all_rows:
                target = quote_identifier(schema, profile.engine) + "." + quote_identifier(table, profile.engine)
                full_backup_rows = self._database.fetch_all(
                    alias, "INSERT_FULL_TABLE_BACKUP_PREFLIGHT", f"SELECT * FROM {target}"
                )
                existing_rows.extend(full_backup_rows)

            ticket_id = uuid.uuid4().hex[:12]
            backup_rows = list(existing_rows)
            backup_rows.extend(
                {"$record_type": "proposed_insert", "data": dict(row)} for row in rows
            )
            backup_path = self._write_backup(
                alias, backup_directory, "insert", schema, table,
                {
                    "proposed_rows": len(rows),
                    "existing_key_matches": len(existing_rows),
                    "unique_keys": keys,
                    "preflight_conflicts": conflict_details,
                },
                backup_rows, ticket_id,
            )
            if conflict_details:
                return {
                    "status": "blocked_by_conflict",
                    "target": f"{schema}.{table}",
                    "conflicts": conflict_details,
                    "backup_path": backup_path,
                    "message": "发现主键或唯一键冲突，整个新增批次已停止；不会转成更新。",
                }
            statements = [compile_insert(profile.engine, schema, table, row) for row in rows]
            ticket = self._make_ticket(
                ticket_id, alias, "insert", schema, table, statements, checks, backup_path,
                {
                    "target": f"{schema}.{table}",
                    "proposed_rows": len(rows),
                    "rows": [dict(row) for row in rows],
                    "sample": [dict(row) for row in rows[:5]],
                    "expected_counts": [1] * len(rows),
                    "full_table_backup": not keys or not usable_for_all_rows,
                },
            )
            self._log_prepared_statements(ticket)
            return self._preview(ticket)
        except Exception as exc:
            if isinstance(exc, (WriteValidationError, QueryError, BackupRequiredError, ValueError)):
                self._reject(alias, "PREPARE_INSERT", request, exc)
            raise

    def prepare_ddl(
        self,
        alias: str,
        schema: str | None,
        table: str,
        operation: str,
        definition: Mapping[str, Any],
        backup_directory: str,
    ) -> dict[str, Any]:
        request = {"schema": schema, "table": table, "operation": operation, "definition": definition}
        try:
            profile = self._profile(alias)
            schema = schema.strip() if isinstance(schema, str) and schema.strip() else profile.schema
            if not schema or not isinstance(definition, Mapping):
                raise WriteValidationError("DDL requires a schema and structured definition.")
            operation = operation.strip().lower()
            if operation == "create_table":
                if set(definition) - {"columns", "primary_key", "unique_constraints"}:
                    raise WriteValidationError("Create-table definition contains unsupported properties.")
                ddl = compile_create_table(
                    profile.engine, schema, table, definition.get("columns", []),
                    definition.get("primary_key"), definition.get("unique_constraints"),
                )
                if self._database.table_exists(alias, schema, table):
                    raise WriteValidationError(
                        "A same-named object already exists in the target schema; table creation was blocked."
                    )
                structure = None
                backup_rows: list[dict[str, Any]] = []
                exists_sql = table_exists_query(profile.engine)
                if profile.engine == "oracle":
                    exists_params = {"schema": schema, "table": table}
                elif profile.engine == "postgres":
                    exists_params = (schema, table, schema, table)
                else:
                    exists_params = (schema, table)
                checks = [{"sql": exists_sql, "parameters": exists_params, "must_be_empty": True}]
            elif operation in {"add_column", "modify_column"}:
                if set(definition) != {"column"}:
                    raise WriteValidationError("Column DDL requires only a structured column definition.")
                ddl = compile_add_or_modify_column(
                    profile.engine, schema, table, definition.get("column", {}),
                    "add" if operation == "add_column" else "modify",
                )
                structure = self._database.describe_table(alias, schema, table)
                names = {
                    str(column.get("COLUMN_NAME", column.get("column_name", ""))).lower()
                    for column in structure["columns"]
                }
                column_name = str(definition["column"].get("name", "")).lower()
                if operation == "add_column" and column_name in names:
                    raise WriteValidationError("The new column already exists.")
                if operation == "modify_column" and column_name not in names:
                    raise WriteValidationError("The column to modify does not exist.")
                target = quote_identifier(schema, profile.engine) + "." + quote_identifier(table, profile.engine)
                select_sql = f"SELECT * FROM {target}"
                backup_rows = self._database.fetch_all(alias, "DDL_TABLE_BACKUP_PREFLIGHT", select_sql)
                checks = [{"sql": select_sql, "parameters": None, "signature": self._signature(backup_rows)}]
                for section, metadata_sql in describe_queries(profile.engine).items():
                    metadata_rows = structure[section]
                    metadata_params = {"schema": schema, "table": table} if profile.engine == "oracle" else (schema, table)
                    checks.append({
                        "sql": metadata_sql, "parameters": metadata_params,
                        "signature": self._signature(metadata_rows),
                    })
            elif operation == "create_index":
                if set(definition) - {"name", "columns", "unique"}:
                    raise WriteValidationError("Create-index definition contains unsupported properties.")
                if "unique" in definition and not isinstance(definition["unique"], bool):
                    raise WriteValidationError("unique must be a boolean value.")
                columns = definition.get("columns", [])
                ddl = compile_create_index(
                    profile.engine, schema, table, definition.get("name", ""), columns,
                    definition.get("unique", False),
                )
                structure = self._database.describe_table(alias, schema, table)
                allowed_columns = {
                    str(column.get("COLUMN_NAME", column.get("column_name", ""))).lower()
                    for column in structure["columns"]
                }
                if any(str(column).lower() not in allowed_columns for column in columns):
                    raise WriteValidationError("Every index column must exist in the target table.")
                if definition.get("unique"):
                    duplicate_sql = self._duplicate_key_query(profile.engine, schema, table, columns)
                    duplicates = self._database._execute(
                        alias, "CHECK_UNIQUE_INDEX_DUPLICATES", duplicate_sql, max_rows=1
                    )["rows"]
                    if duplicates:
                        raise WriteValidationError("Duplicate key values exist; unique index creation was blocked.")
                backup_rows = []
                checks = []
                for section, metadata_sql in describe_queries(profile.engine).items():
                    metadata_rows = structure[section]
                    metadata_params = {"schema": schema, "table": table} if profile.engine == "oracle" else (schema, table)
                    checks.append({
                        "sql": metadata_sql, "parameters": metadata_params,
                        "signature": self._signature(metadata_rows),
                    })
                if definition.get("unique"):
                    checks.append({
                        "sql": self._duplicate_key_query(profile.engine, schema, table, columns),
                        "parameters": None, "must_be_empty": True,
                    })
            else:
                raise WriteValidationError("Supported DDL operations are create_table, add_column, modify_column, create_index.")

            ticket_id = uuid.uuid4().hex[:12]
            backup_path = self._write_backup(
                alias, backup_directory, f"ddl-{operation}", schema, table,
                {"structure": structure, "definition": dict(definition), "preflight_result": "passed"},
                backup_rows, ticket_id,
            )
            ticket = self._make_ticket(
                ticket_id, alias, f"ddl:{operation}", schema, table, [(ddl, None)], checks, backup_path,
                {
                    "target": f"{schema}.{table}",
                    "operation": operation,
                    "definition": dict(definition),
                    "generated_statement_preview": ddl,
                    "backup_rows": len(backup_rows),
                },
            )
            self._log_prepared_statements(ticket)
            return self._preview(ticket)
        except Exception as exc:
            if isinstance(exc, (WriteValidationError, QueryError, BackupRequiredError, ValueError)):
                self._reject(alias, "PREPARE_DDL", request, exc)
            raise

    @staticmethod
    def _duplicate_key_query(engine: str, schema: str, table: str, columns: Sequence[str]) -> str:
        target = quote_identifier(schema, engine) + "." + quote_identifier(table, engine)
        keys = ", ".join(quote_identifier(column, engine) for column in columns)
        return f"SELECT {keys}, COUNT(*) AS duplicate_count FROM {target} GROUP BY {keys} HAVING COUNT(*) > 1"

    def _make_ticket(
        self,
        ticket_id: str,
        alias: str,
        operation: str,
        schema: str,
        table: str,
        statements: Sequence[tuple[str, Any]],
        checks: Sequence[Mapping[str, Any]],
        backup_path: str,
        preview: Mapping[str, Any],
    ) -> dict[str, Any]:
        phrase = f"确认执行 {ticket_id}"
        ticket = {
            "ticket_id": ticket_id,
            "alias": alias,
            "operation": operation,
            "schema": schema,
            "table": table,
            "statements": list(statements),
            "checks": [dict(check) for check in checks],
            "backup_path": backup_path,
            "preview": dict(preview),
            "confirmation_phrase": phrase,
            "expected_counts": list(preview.get("expected_counts", [])),
        }
        self._tickets[ticket_id] = ticket
        return ticket

    def _log_prepared_statements(self, ticket: Mapping[str, Any]) -> None:
        try:
            for index, (sql, parameters) in enumerate(ticket["statements"]):
                self._database._audit.log_statement(
                    connection_alias=ticket["alias"],
                    statement_type=ticket["operation"].upper(),
                    sql=sql,
                    status="prepared",
                    bind_parameters=parameters,
                )
        except Exception:
            self._tickets.pop(ticket["ticket_id"], None)
            raise

    @staticmethod
    def _preview(ticket: Mapping[str, Any]) -> dict[str, Any]:
        preview = dict(ticket["preview"])
        preview.pop("expected_counts", None)
        return {
            "status": "awaiting_confirmation",
            **preview,
            "ticket_id": ticket["ticket_id"],
            "backup_path": ticket["backup_path"],
            "confirmation_phrase": ticket["confirmation_phrase"],
            "message": "请先向用户展示目标、变更、匹配/新增数量和备份路径，并等待明确确认后再执行。",
        }

    def execute_prepared(self, ticket_id: str, confirmation: str) -> dict[str, Any]:
        ticket = self._tickets.get(ticket_id)
        if ticket is None:
            self._database._audit.log_statement(
                connection_alias="unknown",
                statement_type="EXECUTE_PREPARED_CHANGE",
                sql="",
                status="rejected",
                reason="prepared change not found or already used",
            )
            raise QueryError("Prepared change not found or already used; prepare it again.")
        if confirmation != ticket["confirmation_phrase"]:
            for sql, parameters in ticket["statements"]:
                self._database._audit.log_statement(
                    connection_alias=ticket["alias"],
                    statement_type=ticket["operation"].upper(),
                    sql=sql,
                    status="rejected",
                    reason="explicit confirmation did not match the prepared change",
                    bind_parameters=parameters,
                )
            raise ConfirmationRequired("Confirmation text does not match the prepared change.")
        self._profile(ticket["alias"])
        try:
            affected = self._execute_ticket(ticket)
        except Exception:
            self._tickets.pop(ticket_id, None)
            raise
        self._tickets.pop(ticket_id, None)
        return {
            "status": "completed",
            "operation": ticket["operation"],
            "target": f"{ticket['schema']}.{ticket['table']}",
            "affected_count": affected,
            "backup_path": ticket["backup_path"],
        }

    def _execute_ticket(self, ticket: Mapping[str, Any]) -> int:
        alias = ticket["alias"]
        connection = None
        cursor = None
        affected = 0
        committed = False
        statement_type = ticket["operation"].upper()
        started_statements: list[tuple[str, Any]] = []
        executed_statements: list[tuple[str, Any, int]] = []
        try:
            connection = self._database._connection_factory(self._database._profile(alias))
            cursor = connection.cursor()
            for check in ticket["checks"]:
                self._database._audit.log_statement(
                    connection_alias=alias,
                    statement_type="CONFIRMATION_RECHECK",
                    sql=check["sql"],
                    status="started",
                    bind_parameters=check.get("parameters"),
                )
                parameters = check.get("parameters")
                if parameters is None or parameters == () or parameters == {}:
                    cursor.execute(check["sql"])
                else:
                    cursor.execute(check["sql"], parameters)
                current = rows_as_dicts(cursor.fetchall(), cursor.description or [])
                self._database._audit.log_statement(
                    connection_alias=alias,
                    statement_type="CONFIRMATION_RECHECK",
                    sql=check["sql"],
                    status="completed",
                    row_count=len(current),
                    bind_parameters=parameters,
                )
                if "signature" in check and self._signature(current) != check["signature"]:
                    raise StaleChangeError("Target data changed after preparation. Re-prepare the change.")
                if check.get("must_be_empty") and current:
                    raise StaleChangeError("A unique-key conflict appeared after preparation. Re-prepare the change.")

            for index, (sql, parameters) in enumerate(ticket["statements"]):
                self._database._audit.log_statement(
                    connection_alias=alias,
                    statement_type=statement_type,
                    sql=sql,
                    status="started",
                    bind_parameters=parameters,
                )
                started_statements.append((sql, parameters))
                if parameters is None or parameters == () or parameters == {}:
                    cursor.execute(sql)
                else:
                    cursor.execute(sql, parameters)
                row_count = getattr(cursor, "rowcount", 0)
                if index < len(ticket["expected_counts"]) and row_count != ticket["expected_counts"][index]:
                    raise StaleChangeError(
                        "The affected row count changed after preview. The transaction was rolled back; prepare the change again."
                    )
                affected += max(0, int(row_count))
                executed_statements.append((sql, parameters, row_count))
            connection.commit()
            committed = True
            for sql, parameters, row_count in executed_statements:
                self._database._audit.log_statement(
                    connection_alias=alias,
                    statement_type=statement_type,
                    sql=sql,
                    status="completed",
                    duration_ms=None,
                    row_count=row_count,
                    bind_parameters=parameters,
                )
            return affected
        except Exception as exc:
            if committed:
                raise DatabaseOperationError(
                    "The database committed the prepared change, but its final audit record could not be written. Verify the database state."
                ) from exc
            if connection is not None:
                try:
                    connection.rollback()
                except Exception:
                    pass
            for sql, parameters in started_statements:
                self._database._audit.log_statement(
                    connection_alias=alias,
                    statement_type=statement_type,
                    sql=sql,
                    status="failed" if started_statements and (sql, parameters) == started_statements[-1] else "rolled_back",
                    reason=type(exc).__name__,
                    bind_parameters=parameters,
                )
            if isinstance(exc, (DatabaseOperationError, StaleChangeError)):
                raise
            if ticket["operation"].startswith("ddl:"):
                raise DatabaseOperationError(
                    f"DDL execution failed ({type(exc).__name__}). Some databases auto-commit DDL; inspect the schema before preparing a retry."
                ) from exc
            raise DatabaseOperationError(f"Prepared change failed ({type(exc).__name__}); transaction rolled back where supported.") from exc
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

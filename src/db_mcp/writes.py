from __future__ import annotations

import math
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Mapping, Sequence

from .conditions import ConditionError, compile_where
from .queries import QueryError, quote_identifier


class WriteValidationError(ValueError):
    """Raised when structured write input is incomplete or unsafe."""


_ENGINES = {"oracle", "dameng", "mysql", "sqlserver", "postgres"}
_COLUMN_KEYS = {"name", "type", "length", "precision", "scale", "nullable", "default", "unique"}


def _engine(engine: str) -> str:
    normalized = engine.strip().lower()
    if normalized not in _ENGINES:
        raise WriteValidationError(f"Unsupported database type: {engine}")
    return normalized


def _target(engine: str, schema: str | None, table: str) -> str:
    result = quote_identifier(table, engine)
    if schema:
        result = quote_identifier(schema, engine) + "." + result
    return result


def _literal(value: Any, engine: str) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        if engine in {"mysql", "postgres"}:
            return "TRUE" if value else "FALSE"
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise WriteValidationError("A default decimal must be finite.")
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise WriteValidationError("A default number must be finite.")
        return repr(value)
    if isinstance(value, (str, date, datetime)):
        text = value.isoformat() if isinstance(value, (date, datetime)) else value
        if any(ord(char) < 32 for char in text):
            raise WriteValidationError("A default string cannot contain control characters.")
        return "'" + text.replace("'", "''") + "'"
    raise WriteValidationError("Defaults must be scalar literal values, not SQL expressions.")


def _type_sql(engine: str, column: Mapping[str, Any]) -> str:
    type_name = str(column.get("type", "")).strip().lower()
    length = column.get("length")
    precision = column.get("precision")
    scale = column.get("scale", 0)
    if type_name == "varchar":
        if not isinstance(length, int) or not 1 <= length <= 2000:
            raise WriteValidationError("varchar requires length from 1 to 2000.")
    if type_name == "binary":
        if engine == "postgres":
            if "length" in column:
                raise WriteValidationError("PostgreSQL BYTEA does not support a length constraint.")
        elif not isinstance(length, int) or not 1 <= length <= 2000:
            raise WriteValidationError("binary requires length from 1 to 2000.")
    if type_name == "decimal":
        if not isinstance(precision, int) or not 1 <= precision <= 38:
            raise WriteValidationError("decimal requires precision from 1 to 38.")
        if not isinstance(scale, int) or not 0 <= scale <= precision:
            raise WriteValidationError("decimal scale must be between 0 and precision.")

    if type_name == "integer":
        return {"oracle": "NUMBER(10)", "dameng": "INT", "mysql": "INT", "sqlserver": "INT", "postgres": "INTEGER"}[engine]
    if type_name == "bigint":
        return {"oracle": "NUMBER(19)", "dameng": "BIGINT", "mysql": "BIGINT", "sqlserver": "BIGINT", "postgres": "BIGINT"}[engine]
    if type_name == "decimal":
        return f"DECIMAL({precision},{scale})"
    if type_name == "varchar":
        return {
            "oracle": f"VARCHAR2({length})", "dameng": f"VARCHAR({length})",
            "mysql": f"VARCHAR({length})", "sqlserver": f"NVARCHAR({length})", "postgres": f"VARCHAR({length})",
        }[engine]
    if type_name == "text":
        return {"oracle": "CLOB", "dameng": "CLOB", "mysql": "TEXT", "sqlserver": "NVARCHAR(MAX)", "postgres": "TEXT"}[engine]
    if type_name == "date":
        return "DATE"
    if type_name == "datetime":
        return {"oracle": "TIMESTAMP", "dameng": "TIMESTAMP", "mysql": "DATETIME", "sqlserver": "DATETIME2", "postgres": "TIMESTAMP"}[engine]
    if type_name == "boolean":
        return {"oracle": "NUMBER(1)", "dameng": "BIT", "mysql": "BOOLEAN", "sqlserver": "BIT", "postgres": "BOOLEAN"}[engine]
    if type_name == "binary":
        return {
            "oracle": f"RAW({length})", "dameng": f"VARBINARY({length})",
            "mysql": f"VARBINARY({length})", "sqlserver": f"VARBINARY({length})", "postgres": "BYTEA",
        }[engine]
    raise WriteValidationError(f"Unsupported common column type: {type_name}")


def _column_definition(engine: str, column: Mapping[str, Any]) -> tuple[str, bool]:
    if not isinstance(column, Mapping) or not {"name", "type"}.issubset(column):
        raise WriteValidationError("Each column requires a name and common type.")
    if set(column) - _COLUMN_KEYS:
        raise WriteValidationError("Column definitions contain unsupported properties.")
    name = quote_identifier(column["name"], engine)
    data_type = _type_sql(engine, column)
    nullable = column.get("nullable", True)
    unique = column.get("unique", False)
    if not isinstance(nullable, bool) or not isinstance(unique, bool):
        raise WriteValidationError("nullable and unique must be boolean values.")
    parts = [name, data_type]
    if "default" in column:
        parts.extend(["DEFAULT", _literal(column["default"], engine)])
    parts.append("NULL" if nullable else "NOT NULL")
    return " ".join(parts), unique


def compile_update(
    engine: str,
    schema: str | None,
    table: str,
    assignments: Mapping[str, Any],
    where: Any,
) -> tuple[str, tuple[Any, ...] | dict[str, Any]]:
    engine = _engine(engine)
    if not isinstance(assignments, Mapping) or not assignments:
        raise WriteValidationError("At least one column assignment is required.")
    if where is None:
        raise WriteValidationError("UPDATE requires a non-empty structured WHERE condition.")
    target = _target(engine, schema, table)
    set_parts: list[str] = []
    positional: list[Any] = []
    named: dict[str, Any] = {}
    for index, (column, value) in enumerate(assignments.items()):
        quoted = quote_identifier(column, engine)
        if engine == "oracle":
            key = f"set{index}"
            named[key] = value
            placeholder = f":{key}"
        elif engine in {"mysql", "postgres"}:
            positional.append(value)
            placeholder = "%s"
        else:
            positional.append(value)
            placeholder = "?"
        set_parts.append(f"{quoted} = {placeholder}")
    try:
        where_sql, where_params = compile_where(where, engine)
    except ConditionError as exc:
        raise WriteValidationError(str(exc)) from exc
    if engine == "oracle":
        named.update(where_params)
        params: tuple[Any, ...] | dict[str, Any] = named
    else:
        positional.extend(where_params)
        params = tuple(positional)
    return f"UPDATE {target} SET {', '.join(set_parts)} {where_sql}", params


def compile_insert(
    engine: str,
    schema: str | None,
    table: str,
    row: Mapping[str, Any],
) -> tuple[str, tuple[Any, ...] | dict[str, Any]]:
    engine = _engine(engine)
    if not isinstance(row, Mapping) or not row:
        raise WriteValidationError("An inserted row must contain at least one column.")
    columns = list(row.keys())
    quoted_columns = [quote_identifier(column, engine) for column in columns]
    if engine == "oracle":
        placeholders = [f":v{index}" for index in range(len(columns))]
        parameters: tuple[Any, ...] | dict[str, Any] = {
            f"v{index}": row[column] for index, column in enumerate(columns)
        }
    elif engine in {"mysql", "postgres"}:
        placeholders = ["%s"] * len(columns)
        parameters = tuple(row[column] for column in columns)
    else:
        placeholders = ["?"] * len(columns)
        parameters = tuple(row[column] for column in columns)
    sql = (
        f"INSERT INTO {_target(engine, schema, table)} ({', '.join(quoted_columns)}) "
        f"VALUES ({', '.join(placeholders)})"
    )
    return sql, parameters


def compile_create_table(
    engine: str,
    schema: str | None,
    table: str,
    columns: Sequence[Mapping[str, Any]],
    primary_key: Sequence[str] | None = None,
    unique_constraints: Sequence[Sequence[str]] | None = None,
) -> str:
    engine = _engine(engine)
    if not isinstance(columns, Sequence) or isinstance(columns, (str, bytes)) or not columns:
        raise WriteValidationError("A table requires at least one column.")
    definitions: list[str] = []
    unique_keys: list[list[str]] = []
    names: set[str] = set()
    for column in columns:
        definition, unique = _column_definition(engine, column)
        normalized_name = str(column["name"]).lower()
        if normalized_name in names:
            raise WriteValidationError(f"Duplicate column name: {column['name']}")
        names.add(normalized_name)
        definitions.append(definition)
        if unique:
            unique_keys.append([str(column["name"])])
    if primary_key:
        key_columns = [quote_identifier(value, engine) for value in primary_key]
        if any(value.lower() not in names for value in primary_key):
            raise WriteValidationError("Primary-key columns must exist in the table definition.")
        definitions.append(f"PRIMARY KEY ({', '.join(key_columns)})")
    for key in unique_constraints or []:
        if not key:
            raise WriteValidationError("Unique constraints cannot be empty.")
        if any(value.lower() not in names for value in key):
            raise WriteValidationError("Unique-key columns must exist in the table definition.")
        definitions.append(f"UNIQUE ({', '.join(quote_identifier(value, engine) for value in key)})")
    for key in unique_keys:
        definitions.append(f"UNIQUE ({quote_identifier(key[0], engine)})")
    return f"CREATE TABLE {_target(engine, schema, table)} ({', '.join(definitions)})"


def compile_add_or_modify_column(
    engine: str,
    schema: str | None,
    table: str,
    column: Mapping[str, Any],
    operation: str,
) -> str:
    engine = _engine(engine)
    operation = operation.strip().lower()
    if operation not in {"add", "modify"}:
        raise WriteValidationError("Column DDL supports only add or modify.")
    definition, unique = _column_definition(engine, column)
    if unique:
        raise WriteValidationError("Adding or modifying a column cannot create a unique constraint.")
    target = _target(engine, schema, table)
    if operation == "add":
        if engine in {"oracle", "dameng"}:
            return f"ALTER TABLE {target} ADD ({definition})"
        return f"ALTER TABLE {target} ADD COLUMN {definition}"
    if engine == "mysql":
        return f"ALTER TABLE {target} MODIFY COLUMN {definition}"
    if engine == "sqlserver":
        if "default" in column:
            raise WriteValidationError("SQL Server column modification does not accept a default value in the same ALTER COLUMN operation.")
        definition_parts = definition.split(" ", 2)
        return f"ALTER TABLE {target} ALTER COLUMN {definition_parts[0]} {definition_parts[1]} {definition_parts[2]}"
    if engine == "dameng":
        return f"ALTER TABLE {target} MODIFY {definition}"
    if engine == "postgres":
        name = quote_identifier(column["name"], engine)
        clauses = [f"ALTER COLUMN {name} TYPE {_type_sql(engine, column)}"]
        if "nullable" in column:
            clauses.append(
                f"ALTER COLUMN {name} {'DROP' if column['nullable'] else 'SET'} NOT NULL"
            )
        if "default" in column:
            clauses.append(f"ALTER COLUMN {name} SET DEFAULT {_literal(column['default'], engine)}")
        return f"ALTER TABLE {target} " + ", ".join(clauses)
    column_definition = definition.split(" ", 1)[1]
    return f"ALTER TABLE {target} MODIFY ({definition.split(' ', 1)[0]} {column_definition})"


def compile_create_index(
    engine: str,
    schema: str | None,
    table: str,
    index_name: str,
    columns: Sequence[str],
    unique: bool = False,
) -> str:
    engine = _engine(engine)
    if not isinstance(unique, bool):
        raise WriteValidationError("unique must be a boolean value.")
    if not isinstance(columns, Sequence) or isinstance(columns, (str, bytes)) or not columns:
        raise WriteValidationError("An index requires at least one column.")
    index = quote_identifier(index_name, engine)
    target = _target(engine, schema, table)
    key_columns = ", ".join(quote_identifier(column, engine) for column in columns)
    unique_sql = "UNIQUE " if unique else ""
    return f"CREATE {unique_sql}INDEX {index} ON {target} ({key_columns})"

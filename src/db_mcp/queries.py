from __future__ import annotations

from typing import Any, Iterable, Sequence


class QueryError(ValueError):
    """Raised when a database read request cannot be safely constructed."""


_ENGINES = {"oracle", "dameng", "mysql", "sqlserver", "postgres"}
_MAX_ROWS = 1000
DEFAULT_SCHEMA_PAGE_SIZE = 50
MAX_SCHEMA_PAGE_SIZE = _MAX_ROWS


def quote_identifier(value: str, engine: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise QueryError("Schema and table names are required.")
    if any(token in value for token in (";", "--", "/*", "*/", "\x00")):
        raise QueryError("Unsafe characters in an identifier.")
    parts = value.split(".")
    if any(not part for part in parts):
        raise QueryError("Invalid qualified identifier.")
    if engine == "mysql":
        return ".".join(f"`{part.replace('`', '``')}`" for part in parts)
    if engine == "sqlserver":
        return ".".join(f"[{part.replace(']', ']]')}]" for part in parts)
    return ".".join(f'"{part.replace(chr(34), chr(34) * 2)}"' for part in parts)


def compile_table_page(
    schema: str | None,
    table: str,
    engine: str,
    page: int = 1,
    page_size: int = 100,
) -> tuple[str, tuple[Any, ...] | dict[str, Any]]:
    engine = engine.strip().lower()
    if engine not in _ENGINES:
        raise QueryError(f"Unsupported database type: {engine}")
    if not isinstance(page, int) or page < 1:
        raise QueryError("Page must be a positive integer.")
    if not isinstance(page_size, int) or page_size < 1:
        raise QueryError("Page size must be a positive integer.")
    page_size = min(page_size, _MAX_ROWS)
    target = quote_identifier(table, engine)
    if schema:
        target = quote_identifier(schema, engine) + "." + target
    offset = (page - 1) * page_size
    if engine in {"mysql", "postgres"}:
        return f"SELECT * FROM {target} LIMIT %s OFFSET %s", (page_size, offset)
    if engine == "sqlserver":
        return (
            f"SELECT * FROM {target} ORDER BY (SELECT NULL) OFFSET ? ROWS FETCH NEXT ? ROWS ONLY",
            (offset, page_size),
        )
    if engine == "oracle":
        return (
            f"SELECT * FROM {target} ORDER BY ROWID OFFSET :offset ROWS FETCH NEXT :limit ROWS ONLY",
            {"offset": offset, "limit": page_size},
        )
    return (
        f"SELECT * FROM {target} OFFSET ? ROWS FETCH NEXT ? ROWS ONLY",
        (offset, page_size),
    )


def rows_as_dicts(rows: Iterable[Sequence[Any]], description: Sequence[Sequence[Any]]) -> list[dict[str, Any]]:
    names = [column[0] for column in description]
    return [dict(zip(names, row)) for row in rows]


def fetch_result(cursor: Any, limit: int = _MAX_ROWS) -> dict[str, Any]:
    if cursor.description is None:
        return {"columns": [], "rows": [], "truncated": False}
    bounded_limit = min(max(int(limit), 1), _MAX_ROWS)
    fetched = cursor.fetchmany(bounded_limit + 1)
    truncated = len(fetched) > bounded_limit
    return {
        "columns": [column[0] for column in cursor.description],
        "rows": rows_as_dicts(fetched[:bounded_limit], cursor.description),
        "truncated": truncated,
    }


def _schema_catalog(engine: str) -> tuple[str, str, str]:
    engine = engine.strip().lower()
    if engine == "oracle":
        return (
            "all_users",
            "username",
            "username NOT IN ('SYS', 'SYSTEM', 'OUTLN', 'DBSNMP')",
        )
    if engine == "dameng":
        return (
            "SYS.SYSOBJECTS",
            "NAME",
            "TYPE$ = 'SCH' AND NAME NOT IN ('SYS', 'SYSTEM', 'OUTLN', 'DBSNMP')",
        )
    if engine == "mysql":
        return (
            "information_schema.schemata",
            "schema_name",
            "schema_name NOT IN ('information_schema', 'mysql', 'performance_schema', 'sys')",
        )
    if engine == "sqlserver":
        return (
            "sys.schemas",
            "name",
            "name NOT IN ('sys', 'INFORMATION_SCHEMA', 'guest')",
        )
    if engine == "postgres":
        return (
            "information_schema.schemata",
            "schema_name",
            "schema_name <> 'information_schema' AND schema_name !~ '^pg_'",
        )
    raise QueryError(f"Unsupported database type: {engine}")


def schema_count_query(engine: str) -> tuple[str, tuple[Any, ...]]:
    catalog, _, filter_sql = _schema_catalog(engine)
    return f"SELECT COUNT(*) AS total_count FROM {catalog} WHERE {filter_sql}", ()


def schema_query(
    engine: str,
    page: int = 1,
    page_size: int = DEFAULT_SCHEMA_PAGE_SIZE,
) -> tuple[str, tuple[Any, ...] | dict[str, Any]]:
    engine = engine.strip().lower()
    if engine not in _ENGINES:
        raise QueryError(f"Unsupported database type: {engine}")
    if not isinstance(page, int) or page < 1:
        raise QueryError("Page must be a positive integer.")
    if not isinstance(page_size, int) or page_size < 1:
        raise QueryError("Page size must be a positive integer.")
    page_size = min(page_size, _MAX_ROWS)
    catalog, name_column, filter_sql = _schema_catalog(engine)
    offset = (page - 1) * page_size
    projection = name_column if engine == "mysql" else f"{name_column} AS schema_name"
    sql = (
        f"SELECT {projection} FROM {catalog} "
        f"WHERE {filter_sql} ORDER BY {name_column}"
    )
    if engine == "oracle":
        return (
            f"{sql} OFFSET :offset ROWS FETCH NEXT :page_size ROWS ONLY",
            {"offset": offset, "page_size": page_size + 1},
        )
    if engine in {"mysql", "postgres"}:
        return f"{sql} LIMIT %s OFFSET %s", (page_size + 1, offset)
    return f"{sql} OFFSET ? ROWS FETCH NEXT ? ROWS ONLY", (offset, page_size + 1)


def table_query(engine: str) -> str:
    engine = engine.strip().lower()
    if engine in {"oracle", "dameng"}:
        placeholder = ":schema" if engine == "oracle" else "?"
        return (
            "SELECT owner AS schema_name, table_name FROM all_tables "
            f"WHERE owner = {placeholder} ORDER BY table_name"
        )
    if engine == "mysql":
        return (
            "SELECT table_schema AS schema_name, table_name FROM information_schema.tables "
            "WHERE table_schema = %s AND table_type = 'BASE TABLE' ORDER BY table_name"
        )
    if engine == "postgres":
        return (
            "SELECT table_schema AS schema_name, table_name FROM information_schema.tables "
            "WHERE table_schema = %s AND table_type = 'BASE TABLE' ORDER BY table_name"
        )
    if engine == "sqlserver":
        return (
            "SELECT TABLE_SCHEMA AS schema_name, TABLE_NAME AS table_name FROM INFORMATION_SCHEMA.TABLES "
            "WHERE TABLE_SCHEMA = ? AND TABLE_TYPE = 'BASE TABLE' ORDER BY TABLE_NAME"
        )
    raise QueryError(f"Unsupported database type: {engine}")


def describe_queries(engine: str) -> dict[str, str]:
    engine = engine.strip().lower()
    if engine in {"oracle", "dameng"}:
        schema_bind = ":schema" if engine == "oracle" else "?"
        table_bind = ":table" if engine == "oracle" else "?"
        return {
            "columns": "SELECT column_name, data_type, nullable, data_default AS column_default, column_id "
            f"FROM all_tab_columns WHERE owner = {schema_bind} AND table_name = {table_bind} ORDER BY column_id",
            "primary_keys": "SELECT cols.column_name FROM all_constraints cons "
            "JOIN all_cons_columns cols ON cons.owner = cols.owner AND cons.constraint_name = cols.constraint_name "
            f"WHERE cons.owner = {schema_bind} AND cons.table_name = {table_bind} "
            "AND cons.constraint_type = 'P' ORDER BY cols.position",
            "foreign_keys": "SELECT cols.column_name, cons.r_owner AS referenced_schema, "
            "rcols.table_name AS referenced_table, rcols.column_name AS referenced_column "
            "FROM all_constraints cons JOIN all_cons_columns cols ON cons.owner = cols.owner "
            "AND cons.constraint_name = cols.constraint_name JOIN all_cons_columns rcols "
            "ON cons.r_owner = rcols.owner AND cons.r_constraint_name = rcols.constraint_name "
            f"AND cols.position = rcols.position WHERE cons.owner = {schema_bind} "
            f"AND cons.table_name = {table_bind} AND cons.constraint_type = 'R' "
            "ORDER BY cons.constraint_name, cols.position",
            "indexes": "SELECT ic.index_name, ic.column_name, ic.column_position, i.uniqueness "
            "FROM all_ind_columns ic JOIN all_indexes i ON ic.index_owner = i.owner "
            "AND ic.index_name = i.index_name AND ic.table_owner = i.table_owner "
            "AND ic.table_name = i.table_name "
            f"WHERE ic.table_owner = {schema_bind} AND ic.table_name = {table_bind} "
            "ORDER BY ic.index_name, ic.column_position",
        }
    if engine == "mysql":
        return {
            "columns": "SELECT column_name, column_type AS data_type, is_nullable AS nullable, "
            "column_default, ordinal_position AS column_id FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
            "primary_keys": "SELECT column_name FROM information_schema.key_column_usage "
            "WHERE table_schema = %s AND table_name = %s AND constraint_name = 'PRIMARY' ORDER BY ordinal_position",
            "foreign_keys": "SELECT column_name, referenced_table_schema AS referenced_schema, "
            "referenced_table_name AS referenced_table, referenced_column_name AS referenced_column "
            "FROM information_schema.key_column_usage WHERE table_schema = %s AND table_name = %s "
            "AND referenced_table_name IS NOT NULL ORDER BY constraint_name, ordinal_position",
            "indexes": "SELECT index_name, column_name, seq_in_index AS column_position, "
            "IF(non_unique = 0, 'UNIQUE', 'NONUNIQUE') AS uniqueness FROM information_schema.statistics "
            "WHERE table_schema = %s AND table_name = %s ORDER BY index_name, seq_in_index",
        }
    if engine == "postgres":
        return {
            "columns": "SELECT column_name, data_type, is_nullable AS nullable, "
            "column_default, ordinal_position AS column_id FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
            "primary_keys": "SELECT kcu.column_name FROM information_schema.table_constraints tc "
            "JOIN information_schema.key_column_usage kcu ON tc.constraint_catalog = kcu.constraint_catalog "
            "AND tc.constraint_schema = kcu.constraint_schema AND tc.constraint_name = kcu.constraint_name "
            "AND tc.table_schema = kcu.table_schema AND tc.table_name = kcu.table_name "
            "WHERE tc.constraint_type = 'PRIMARY KEY' AND tc.table_schema = %s AND tc.table_name = %s "
            "ORDER BY kcu.ordinal_position",
            "foreign_keys": "SELECT src_att.attname AS column_name, ref_ns.nspname AS referenced_schema, "
            "ref_tbl.relname AS referenced_table, ref_att.attname AS referenced_column "
            "FROM pg_catalog.pg_constraint c "
            "JOIN pg_catalog.pg_class src_tbl ON src_tbl.oid = c.conrelid "
            "JOIN pg_catalog.pg_namespace src_ns ON src_ns.oid = src_tbl.relnamespace "
            "JOIN pg_catalog.pg_class ref_tbl ON ref_tbl.oid = c.confrelid "
            "JOIN pg_catalog.pg_namespace ref_ns ON ref_ns.oid = ref_tbl.relnamespace "
            "CROSS JOIN LATERAL unnest(c.conkey) WITH ORDINALITY AS src_key(attnum, ordinality) "
            "JOIN LATERAL unnest(c.confkey) WITH ORDINALITY AS ref_key(attnum, ordinality) "
            "ON ref_key.ordinality = src_key.ordinality "
            "JOIN pg_catalog.pg_attribute src_att ON src_att.attrelid = src_tbl.oid AND src_att.attnum = src_key.attnum "
            "JOIN pg_catalog.pg_attribute ref_att ON ref_att.attrelid = ref_tbl.oid AND ref_att.attnum = ref_key.attnum "
            "WHERE c.contype = 'f' AND src_ns.nspname = %s AND src_tbl.relname = %s "
            "ORDER BY c.conname, src_key.ordinality",
            "indexes": "SELECT idx.relname AS index_name, att.attname AS column_name, "
            "key.ordinality AS column_position, CASE WHEN ind.indisunique THEN 'UNIQUE' ELSE 'NONUNIQUE' END AS uniqueness "
            "FROM pg_catalog.pg_class tbl JOIN pg_catalog.pg_namespace ns ON ns.oid = tbl.relnamespace "
            "JOIN pg_catalog.pg_index ind ON ind.indrelid = tbl.oid "
            "JOIN pg_catalog.pg_class idx ON idx.oid = ind.indexrelid "
            "CROSS JOIN LATERAL unnest(ind.indkey) WITH ORDINALITY AS key(attnum, ordinality) "
            "JOIN pg_catalog.pg_attribute att ON att.attrelid = tbl.oid AND att.attnum = key.attnum "
            "WHERE ns.nspname = %s AND tbl.relname = %s AND key.ordinality <= array_length(ind.indclass, 1) "
            "ORDER BY idx.relname, key.ordinality",
        }
    if engine == "sqlserver":
        return {
            "columns": "SELECT COLUMN_NAME AS column_name, DATA_TYPE AS data_type, IS_NULLABLE AS nullable, "
            "COLUMN_DEFAULT AS column_default, ORDINAL_POSITION AS column_id FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ? ORDER BY ORDINAL_POSITION",
            "primary_keys": "SELECT k.COLUMN_NAME AS column_name FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS t "
            "JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE k ON t.CONSTRAINT_NAME = k.CONSTRAINT_NAME "
            "AND t.TABLE_SCHEMA = k.TABLE_SCHEMA WHERE t.TABLE_SCHEMA = ? AND t.TABLE_NAME = ? "
            "AND t.CONSTRAINT_TYPE = 'PRIMARY KEY' ORDER BY k.ORDINAL_POSITION",
            "foreign_keys": "SELECT pc.name AS column_name, rs.name AS referenced_schema, "
            "rt.name AS referenced_table, rc.name AS referenced_column FROM sys.foreign_key_columns f "
            "JOIN sys.tables pt ON f.parent_object_id = pt.object_id "
            "JOIN sys.schemas ps ON pt.schema_id = ps.schema_id "
            "JOIN sys.columns pc ON f.parent_object_id = pc.object_id AND f.parent_column_id = pc.column_id "
            "JOIN sys.tables rt ON f.referenced_object_id = rt.object_id "
            "JOIN sys.schemas rs ON rt.schema_id = rs.schema_id "
            "JOIN sys.columns rc ON f.referenced_object_id = rc.object_id AND f.referenced_column_id = rc.column_id "
            "WHERE ps.name = ? AND pt.name = ? ORDER BY f.constraint_object_id, f.constraint_column_id",
            "indexes": "SELECT i.name AS index_name, c.name AS column_name, ic.key_ordinal AS column_position, "
            "CASE WHEN i.is_unique = 1 THEN 'UNIQUE' ELSE 'NONUNIQUE' END AS uniqueness "
            "FROM sys.indexes i JOIN sys.index_columns ic ON i.object_id = ic.object_id AND i.index_id = ic.index_id "
            "JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id "
            "JOIN sys.tables t ON i.object_id = t.object_id JOIN sys.schemas s ON t.schema_id = s.schema_id "
            "WHERE s.name = ? AND t.name = ? AND ic.key_ordinal > 0 ORDER BY i.name, ic.key_ordinal",
        }
    raise QueryError(f"Unsupported database type: {engine}")


def unique_key_query(engine: str) -> str:
    engine = engine.strip().lower()
    if engine in {"oracle", "dameng"}:
        schema = ":schema" if engine == "oracle" else "?"
        table = ":table" if engine == "oracle" else "?"
        return (
            "SELECT i.index_name AS constraint_name, 'U' AS key_type, c.column_name, "
            "c.column_position AS ordinal_position FROM all_indexes i "
            "JOIN all_ind_columns c ON i.owner = c.index_owner AND i.index_name = c.index_name "
            "AND i.table_name = c.table_name "
            f"WHERE i.owner = {schema} AND i.table_name = {table} AND i.uniqueness = 'UNIQUE' "
            "ORDER BY i.index_name, c.column_position"
        )
    if engine == "mysql":
        return (
            "SELECT index_name AS constraint_name, IF(index_name = 'PRIMARY', 'P', 'U') AS key_type, "
            "column_name, seq_in_index AS ordinal_position FROM information_schema.statistics "
            "WHERE table_schema = %s AND table_name = %s AND non_unique = 0 "
            "ORDER BY index_name, seq_in_index"
        )
    if engine == "sqlserver":
        return (
            "SELECT i.name AS constraint_name, CASE WHEN i.is_primary_key = 1 THEN 'P' ELSE 'U' END AS key_type, "
            "c.name AS column_name, ic.key_ordinal AS ordinal_position FROM sys.indexes i "
            "JOIN sys.index_columns ic ON i.object_id = ic.object_id AND i.index_id = ic.index_id "
            "JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id "
            "JOIN sys.tables t ON i.object_id = t.object_id JOIN sys.schemas s ON t.schema_id = s.schema_id "
            "WHERE s.name = ? AND t.name = ? AND i.is_unique = 1 AND ic.key_ordinal > 0 "
            "ORDER BY i.name, ic.key_ordinal"
        )
    if engine == "postgres":
        return (
            "SELECT idx.relname AS constraint_name, CASE WHEN ind.indisprimary THEN 'P' ELSE 'U' END AS key_type, "
            "att.attname AS column_name, key.ordinality AS ordinal_position "
            "FROM pg_catalog.pg_class tbl JOIN pg_catalog.pg_namespace ns ON ns.oid = tbl.relnamespace "
            "JOIN pg_catalog.pg_index ind ON ind.indrelid = tbl.oid "
            "JOIN pg_catalog.pg_class idx ON idx.oid = ind.indexrelid "
            "CROSS JOIN LATERAL unnest(ind.indkey) WITH ORDINALITY AS key(attnum, ordinality) "
            "JOIN pg_catalog.pg_attribute att ON att.attrelid = tbl.oid AND att.attnum = key.attnum "
            "WHERE ns.nspname = %s AND tbl.relname = %s AND ind.indisunique "
            "AND key.ordinality <= array_length(ind.indclass, 1) ORDER BY idx.relname, key.ordinality"
        )
    raise QueryError(f"Unsupported database type: {engine}")


def table_exists_query(engine: str) -> str:
    engine = engine.strip().lower()
    if engine in {"oracle", "dameng"}:
        schema = ":schema" if engine == "oracle" else "?"
        table = ":table" if engine == "oracle" else "?"
        return f"SELECT table_name FROM all_tables WHERE owner = {schema} AND table_name = {table}"
    if engine == "mysql":
        return "SELECT table_name FROM information_schema.tables WHERE table_schema = %s AND table_name = %s"
    if engine == "sqlserver":
        return "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?"
    if engine == "postgres":
        return (
            "SELECT existing.existing_name AS table_name FROM ("
            "SELECT relation.relname AS existing_name FROM pg_catalog.pg_class relation "
            "JOIN pg_catalog.pg_namespace relation_ns ON relation_ns.oid = relation.relnamespace "
            "WHERE relation_ns.nspname = %s AND relation.relname = %s "
            "UNION "
            "SELECT data_type.typname AS existing_name FROM pg_catalog.pg_type data_type "
            "JOIN pg_catalog.pg_namespace type_ns ON type_ns.oid = data_type.typnamespace "
            "WHERE type_ns.nspname = %s AND data_type.typname = %s"
            ") AS existing"
        )
    raise QueryError(f"Unsupported database type: {engine}")

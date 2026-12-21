from __future__ import annotations

from sqlglot import exp, parse
from sqlglot.errors import ErrorLevel, ParseError, TokenError


class QueryRejected(ValueError):
    """Raised when a SQL request is outside the read-only query contract."""


_ENGINE_DIALECTS = {
    "oracle": "oracle",
    "dameng": "oracle",
    "mysql": "mysql",
    "sqlserver": "tsql",
    # PostgreSQL is a supported connection engine and uses its native SQL grammar.
    "postgres": "postgres",
}
_FORBIDDEN_STATEMENTS = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Create,
    exp.Alter,
    exp.Drop,
    exp.Merge,
    exp.Command,
    exp.Transaction,
)


def validate_read_query(sql: str, engine: str) -> str:
    """Accept exactly one read query and fail closed for other statements."""
    if not isinstance(sql, str) or not sql.strip():
        raise QueryRejected("A query statement is required.")

    dialect = _ENGINE_DIALECTS.get(engine.strip().lower())
    if dialect is None:
        raise QueryRejected(f"Unsupported database type: {engine}")

    try:
        statements = parse(sql, read=dialect, error_level=ErrorLevel.RAISE)
    except (ParseError, TokenError) as exc:
        raise QueryRejected("The SQL could not be classified safely.") from exc

    if len(statements) != 1 or statements[0] is None:
        raise QueryRejected("Exactly one SQL statement is allowed.")

    statement = statements[0]
    if not isinstance(statement, exp.Query):
        raise QueryRejected("Only SELECT or WITH ... SELECT queries are allowed.")

    if any(isinstance(node, _FORBIDDEN_STATEMENTS) for node in statement.walk()):
        raise QueryRejected("Write, DDL, and procedure statements are not allowed.")
    if any(isinstance(node, exp.Into) for node in statement.walk()):
        raise QueryRejected("SELECT INTO is not allowed.")
    if any(isinstance(node, exp.Lock) for node in statement.walk()):
        raise QueryRejected("Locking clauses are not allowed.")

    return sql

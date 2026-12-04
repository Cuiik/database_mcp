from __future__ import annotations

from typing import Any


class ConditionError(ValueError):
    """Raised when a structured WHERE condition is invalid."""


_ENGINES = {"oracle", "dameng", "mysql", "sqlserver", "postgres"}
_BINARY_OPERATORS = {"=", "!=", "<>", ">", ">=", "<", "<=", "like", "not like"}


def _quote_identifier(value: Any, engine: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConditionError("A column name is required.")
    if any(token in value for token in (";", "--", "/*", "*/", "\x00")):
        raise ConditionError("Unsafe characters in column name.")

    parts = value.split(".")
    if any(not part for part in parts):
        raise ConditionError("Invalid qualified column name.")
    if engine == "mysql":
        return ".".join(f"`{part.replace('`', '``')}`" for part in parts)
    if engine == "sqlserver":
        return ".".join(f"[{part.replace(']', ']]')}]" for part in parts)
    return ".".join(f'"{part.replace(chr(34), chr(34) * 2)}"' for part in parts)


def compile_where(where: Any, engine: str) -> tuple[str, tuple[Any, ...] | dict[str, Any]]:
    """Compile a non-empty condition tree using dialect-safe identifiers and binds."""
    engine = engine.strip().lower()
    if engine not in _ENGINES:
        raise ConditionError(f"Unsupported database type: {engine}")

    positional: list[Any] = []
    named: dict[str, Any] = {}

    def bind(value: Any) -> str:
        index = len(positional)
        positional.append(value)
        if engine == "oracle":
            name = f"p{index}"
            named[name] = value
            return f":{name}"
        if engine in {"mysql", "postgres"}:
            return "%s"
        return "?"

    def compile_node(node: Any) -> str:
        if not isinstance(node, dict):
            raise ConditionError("Each condition must be an object.")

        if "op" in node:
            if set(node) != {"op", "conditions"}:
                raise ConditionError("A condition group must contain only op and conditions.")
            group = node["op"]
            if not isinstance(group, str) or group.lower() not in {"and", "or"}:
                raise ConditionError("Condition groups support only AND and OR.")
            children = node["conditions"]
            if not isinstance(children, list) or not children:
                raise ConditionError("Condition groups cannot be empty.")
            return "(" + f" {group.upper()} ".join(compile_node(child) for child in children) + ")"

        allowed_keys = {"column", "operator", "value"}
        if set(node) - allowed_keys or not {"column", "operator"}.issubset(node):
            raise ConditionError("A condition requires column and operator, with an optional value.")
        column = _quote_identifier(node["column"], engine)
        raw_operator = node["operator"]
        if not isinstance(raw_operator, str):
            raise ConditionError("Condition operator must be text.")
        operator = " ".join(raw_operator.lower().split())

        if operator in {"is null", "is not null"}:
            if "value" in node:
                raise ConditionError(f"{operator.upper()} does not take a value.")
            return f"{column} {operator.upper()}"

        if operator in _BINARY_OPERATORS:
            if "value" not in node:
                raise ConditionError(f"{operator.upper()} requires a value.")
            sql_operator = operator.upper() if operator in {"like", "not like"} else operator
            return f"{column} {sql_operator} {bind(node['value'])}"

        if operator in {"in", "not in"}:
            values = node.get("value")
            if not isinstance(values, (list, tuple)) or not values:
                raise ConditionError(f"{operator.upper()} requires a non-empty list.")
            placeholders = ", ".join(bind(value) for value in values)
            return f"{column} {operator.upper()} ({placeholders})"

        if operator == "between":
            values = node.get("value")
            if not isinstance(values, (list, tuple)) or len(values) != 2:
                raise ConditionError("BETWEEN requires exactly two values.")
            return f"{column} BETWEEN {bind(values[0])} AND {bind(values[1])}"

        raise ConditionError(f"Unsupported condition operator: {raw_operator}")

    expression = compile_node(where)
    parameters: tuple[Any, ...] | dict[str, Any]
    parameters = named if engine == "oracle" else tuple(positional)
    return f"WHERE {expression}", parameters

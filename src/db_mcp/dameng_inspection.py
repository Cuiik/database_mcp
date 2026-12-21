"""Fixed, read-only Dameng operational inspection queries."""

import re
from typing import Any

from .queries import QueryError


_SCOPES = ("basic", "space", "session", "lock", "performance", "parameter")
IDENTITY_SQL = (
    "SELECT USER AS LOGIN_USER, SYS_CONTEXT('USERENV', 'CURRENT_SCHEMA') AS CURRENT_SCHEMA FROM DUAL"
)
OBJECT_SQL = (
    "SELECT OBJECT_TYPE, STATUS, CREATED, LAST_DDL_TIME FROM ALL_OBJECTS "
    "WHERE OWNER = ? AND OBJECT_NAME = ? "
    "AND OBJECT_TYPE IN ('TABLE','VIEW','SEQUENCE','PROCEDURE','FUNCTION','PACKAGE','TRIGGER','SYNONYM') "
    "ORDER BY OBJECT_TYPE"
)
OBJECT_SECTIONS = {
    "columns": (
        "SELECT C.COLUMN_ID, C.COLUMN_NAME, C.DATA_TYPE, C.DATA_LENGTH, C.DATA_PRECISION, C.DATA_SCALE, "
        "C.NULLABLE, C.DATA_DEFAULT, M.COMMENTS FROM ALL_TAB_COLUMNS C "
        "LEFT JOIN ALL_COL_COMMENTS M ON M.OWNER = C.OWNER AND M.TABLE_NAME = C.TABLE_NAME "
        "AND M.COLUMN_NAME = C.COLUMN_NAME WHERE C.OWNER = ? AND C.TABLE_NAME = ? ORDER BY C.COLUMN_ID"
    ),
    "statistics": (
        "SELECT NUM_ROWS, BLOCKS, EMPTY_BLOCKS, AVG_ROW_LEN, LAST_ANALYZED, PARTITIONED, TEMPORARY "
        "FROM ALL_TABLES WHERE OWNER = ? AND TABLE_NAME = ?"
    ),
    "sequence": (
        "SELECT MIN_VALUE, MAX_VALUE, INCREMENT_BY, CYCLE_FLAG, ORDER_FLAG, CACHE_SIZE, LAST_NUMBER "
        "FROM ALL_SEQUENCES WHERE SEQUENCE_OWNER = ? AND SEQUENCE_NAME = ?"
    ),
}
_CHECKS = {
    "basic": (
        ("instance", "SELECT INSTANCE_NAME, STATUS$, MODE$, START_TIME FROM V$INSTANCE"),
        ("version", "SELECT BANNER FROM V$VERSION"),
        ("database", "SELECT NAME, STATUS$, ROLE$, ARCH_MODE FROM V$DATABASE"),
    ),
    "space": (
        ("tablespace",
         "SELECT NAME AS TABLESPACE_NAME, STATUS$, TOTAL_SIZE, USED_SIZE, "
         "CASE WHEN TOTAL_SIZE > 0 THEN ROUND(USED_SIZE * 100.0 / TOTAL_SIZE, 2) ELSE 0 END AS USED_PCT "
         "FROM V$TABLESPACE ORDER BY USED_PCT DESC"),
        ("datafile", "SELECT PATH, TOTAL_SIZE, FREE_SIZE, PAGE_SIZE, AUTO_EXTEND, MAX_SIZE FROM V$DATAFILE"),
    ),
    "session": (
        ("session_summary",
         "SELECT USER_NAME, STATE, COUNT(*) AS SESSION_COUNT FROM V$SESSIONS "
         "GROUP BY USER_NAME, STATE ORDER BY SESSION_COUNT DESC"),
    ),
    "lock": (
        ("blocking", "SELECT COUNT(*) AS BLOCKED_COUNT FROM V$LOCK WHERE BLOCKED = 1"),
        ("transactions", "SELECT STATUS, COUNT(*) AS TRANSACTION_COUNT FROM V$TRX GROUP BY STATUS"),
    ),
    "performance": (
        ("wait_events",
         "SELECT EVENT, TOTAL_WAITS, TIME_WAITED, AVERAGE_WAIT_MICRO FROM V$SYSTEM_EVENT ORDER BY TIME_WAITED DESC"),
        ("bufferpool", "SELECT NAME, PAGE_SIZE, N_PAGES, N_DIRTY, N_MAX_PAGES, RAT_HIT FROM V$BUFFERPOOL"),
        ("redo", "SELECT CUR_LSN, FILE_LSN, CKPT_LSN, FREE_SPACE, TOTAL_SPACE, N_RESERVE_WAIT FROM V$RLOG"),
    ),
}
_COMMON_PARAMETERS = (
    "'INSTANCE_NAME','PORT_NUM','MAX_SESSIONS','BUFFER','MEMORY_TARGET','WORKER_THREADS',"
    "'UNDO_RETENTION','COMPATIBLE_MODE','GLOBAL_CHARSET','TEMP_SIZE','SORT_BUF_SIZE'"
)


def inspection_checks(
    scopes: list[str] | None, parameter_name: str | None
) -> tuple[list[str], list[tuple[str, str, str, Any]]]:
    requested = ["basic"] if scopes is None else scopes
    if not isinstance(requested, list) or not requested or any(
        not isinstance(scope, str) or scope not in (*_SCOPES, "all") for scope in requested
    ):
        raise QueryError("Scopes must be a non-empty list of basic, space, session, lock, performance, parameter, or all.")
    selected = list(_SCOPES) if "all" in requested else list(dict.fromkeys(requested))
    if parameter_name is not None:
        if "parameter" not in selected or not isinstance(parameter_name, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]*", parameter_name
        ):
            raise QueryError("A valid exact parameter name requires the parameter scope.")

    checks = []
    for scope in selected:
        if scope == "parameter":
            sql = "SELECT PARA_NAME, PARA_VALUE, DEFAULT_VALUE, PARA_TYPE, SYNC_LEVEL FROM V$DM_INI "
            if parameter_name is None:
                checks.append((scope, "parameters", sql + f"WHERE PARA_NAME IN ({_COMMON_PARAMETERS}) ORDER BY PARA_NAME", None))
            else:
                checks.append((scope, "parameters", sql + "WHERE PARA_NAME = ? ORDER BY PARA_NAME", (parameter_name.upper(),)))
        else:
            checks.extend((scope, name, sql, None) for name, sql in _CHECKS[scope])
    return selected, checks

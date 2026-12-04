from __future__ import annotations

import json
import re
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable


_LOG_NAME = re.compile(r"^database-mcp-(\d{4}-\d{2}-\d{2})\.jsonl$")


def _subtract_months(day: date, months: int) -> date:
    month_index = day.year * 12 + day.month - 1 - months
    year, month_zero_based = divmod(month_index, 12)
    month = month_zero_based + 1
    next_month = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    last_day = (next_month - date.resolution).day
    return date(year, month, min(day.day, last_day))


class AuditLogger:
    """Append statement attempts to project-local daily JSONL files."""

    def __init__(
        self,
        project_root: str | Path,
        now_provider: Callable[[], datetime] | None = None,
    ) -> None:
        self.project_root = Path(project_root)
        self.log_dir = self.project_root / "logs" / "database-mcp"
        self.now_provider = now_provider or (lambda: datetime.now().astimezone())
        self._lock = threading.Lock()
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.cleanup_old_logs()

    def cleanup_old_logs(self) -> None:
        cutoff = _subtract_months(self.now_provider().date(), 6)
        with self._lock:
            for path in self.log_dir.iterdir():
                match = _LOG_NAME.fullmatch(path.name)
                if not path.is_file() or match is None:
                    continue
                try:
                    file_date = date.fromisoformat(match.group(1))
                except ValueError:
                    continue
                if file_date < cutoff:
                    path.unlink()

    def log_statement(
        self,
        *,
        connection_alias: str,
        statement_type: str,
        sql: str,
        status: str,
        reason: str | None = None,
        duration_ms: int | None = None,
        row_count: int | None = None,
        bind_parameters: Any = None,
    ) -> None:
        now = self.now_provider()
        if bind_parameters is None:
            parameter_count = 0
        else:
            try:
                parameter_count = len(bind_parameters)
            except TypeError:
                parameter_count = 1
        record = {
            "timestamp": now.isoformat(),
            "connection_alias": connection_alias,
            "statement_type": statement_type,
            "sql": sql,
            "status": status,
            "reason": reason,
            "duration_ms": duration_ms,
            "row_count": row_count,
            "bind_parameters": {"redacted": True, "count": parameter_count},
        }
        log_path = self.log_dir / f"database-mcp-{now.date().isoformat()}.jsonl"
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        with self._lock:
            with log_path.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(line)
                stream.flush()

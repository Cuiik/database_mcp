from __future__ import annotations

import base64
import json
import os
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Mapping
from uuid import UUID
from uuid import uuid4


def _encode_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return {"$type": "datetime", "value": value.isoformat()}
    if isinstance(value, date):
        return {"$type": "date", "value": value.isoformat()}
    if isinstance(value, Decimal):
        return {"$type": "decimal", "value": str(value)}
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"$type": "bytes", "base64": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, UUID):
        return {"$type": "uuid", "value": str(value)}
    raise TypeError(f"Unsupported backup value type: {type(value).__name__}")


def write_jsonl_backup(
    path: str | Path,
    metadata: Mapping[str, Any],
    rows: Iterable[Mapping[str, Any]],
) -> int:
    """Write a manifest followed by rows without materializing the iterable."""
    backup_path = Path(path)
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    partial_path = backup_path.with_name(f"{backup_path.name}.{uuid4().hex}.partial")
    count = 0
    try:
        with partial_path.open("x", encoding="utf-8", newline="\n") as stream:
            manifest = {"record_type": "manifest", "metadata": dict(metadata)}
            stream.write(json.dumps(manifest, ensure_ascii=False, default=_encode_value) + "\n")
            for row in rows:
                record = {"record_type": "row", "data": dict(row)}
                stream.write(json.dumps(record, ensure_ascii=False, default=_encode_value) + "\n")
                count += 1
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(partial_path, backup_path)
    except BaseException:
        partial_path.unlink(missing_ok=True)
        raise
    return count

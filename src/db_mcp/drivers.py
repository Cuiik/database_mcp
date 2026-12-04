from __future__ import annotations

import importlib
import os
from typing import Any

from .config import ConnectionProfile


class DriverUnavailable(RuntimeError):
    """Raised when the optional native database driver is not installed."""


def _odbc_value(value: str) -> str:
    return "{" + value.replace("}", "}}") + "}"


def connect_database(profile: ConnectionProfile) -> Any:
    """Open a DB-API connection using a lazily imported native Python driver."""
    try:
        if profile.engine == "oracle":
            driver = importlib.import_module("oracledb")
            service = profile.service_name or profile.database
            dsn = f"{profile.host}:{profile.port}/{service}"
            return driver.connect(user=profile.username, password=profile.password, dsn=dsn)

        if profile.engine == "dameng":
            driver = importlib.import_module("dmPython")
            access_mode = (
                driver.DSQL_MODE_READ_WRITE
                if profile.role == "read-write"
                else driver.DSQL_MODE_READ_ONLY
            )
            return driver.connect(
                user=profile.username,
                password=profile.password,
                dsn=f"{profile.host}:{profile.port}",
                autoCommit=False,
                access_mode=access_mode,
            )

        if profile.engine == "mysql":
            driver = importlib.import_module("mysql.connector")
            return driver.connect(
                host=profile.host,
                port=profile.port,
                user=profile.username,
                password=profile.password,
                database=profile.database,
                autocommit=False,
            )

        if profile.engine == "postgres":
            driver = importlib.import_module("psycopg")
            return driver.connect(
                host=profile.host,
                port=profile.port,
                user=profile.username,
                password=profile.password,
                dbname=profile.database,
                autocommit=False,
            )

        if profile.engine == "sqlserver":
            driver = importlib.import_module("pyodbc")
            odbc_driver = os.environ.get(
                "DB_MCP_SQLSERVER_ODBC_DRIVER", "ODBC Driver 18 for SQL Server"
            )
            parts = [
                f"DRIVER={_odbc_value(odbc_driver)}",
                f"SERVER={_odbc_value(profile.host + ',' + str(profile.port))}",
            ]
            if profile.database:
                parts.append(f"DATABASE={_odbc_value(profile.database)}")
            parts.extend(
                [
                    f"UID={_odbc_value(profile.username)}",
                    f"PWD={_odbc_value(profile.password)}",
                    "Encrypt=yes",
                    "TrustServerCertificate=no",
                ]
            )
            return driver.connect(";".join(parts), autocommit=False)
    except ImportError as exc:
        raise DriverUnavailable(
            f"The optional Python driver for {profile.engine} is not installed."
        ) from exc

    raise ValueError(f"Unsupported database type: {profile.engine}")

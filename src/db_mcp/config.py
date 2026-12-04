from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from platformdirs import user_config_path


class ConfigurationError(ValueError):
    """Raised when local connection configuration is incomplete or unsafe."""


_ENGINES = {"oracle", "dameng", "mysql", "sqlserver", "postgres"}
_DEFAULT_PORTS = {"oracle": 1521, "dameng": 5236, "mysql": 3306, "sqlserver": 1433, "postgres": 5432}
_KEYRING_SERVICE = "database-mcp"


@dataclass(frozen=True)
class ConnectionProfile:
    name: str
    engine: str
    host: str
    port: int
    username: str
    password: str = field(repr=False)
    database: str | None = None
    service_name: str | None = None
    schema: str | None = None
    role: str = "read-only"


def default_config_path() -> Path:
    return user_config_path("database-mcp", appauthor=False) / "connections.json"


def _read_keyring_password(alias: str) -> str | None:
    import keyring

    return keyring.get_password(_KEYRING_SERVICE, alias)


def _write_keyring_password(alias: str, password: str) -> None:
    import keyring

    keyring.set_password(_KEYRING_SERVICE, alias, password)


def _delete_keyring_password(alias: str) -> None:
    import keyring

    keyring.delete_password(_KEYRING_SERVICE, alias)


def save_connection_profile(
    values: Mapping[str, Any],
    password: str,
    *,
    config_path: str | Path | None = None,
    secret_writer: Callable[[str, str], None] | None = None,
    secret_reader: Callable[[str], str | None] | None = None,
    secret_deleter: Callable[[str], None] | None = None,
    replace_existing: bool = False,
) -> Path:
    """Store connection metadata in JSON and its password in the OS credential store."""
    name = str(values.get("name", "")).strip()
    if not name:
        raise ConfigurationError("A connection name is required.")
    _make_profile(name, values, password)
    target = Path(config_path or default_config_path())
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        raw = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {"connections": []}
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigurationError(f"Could not read connection profiles from {target}.") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("connections"), list):
        raise ConfigurationError("Connection file must contain a connections list.")
    exists = any(
        isinstance(item, dict) and item.get("name") == name
        for item in raw["connections"]
    )
    if exists and not replace_existing:
        raise ConfigurationError(
            f"Connection '{name}' already exists; explicit replacement is required."
        )

    record = {
        key: values[key]
        for key in (
            "name", "engine", "host", "port", "username", "database",
            "service_name", "schema", "role",
        )
        if values.get(key) not in (None, "")
    }
    updated = [item for item in raw["connections"] if not isinstance(item, dict) or item.get("name") != name]
    updated.append(record)
    serialized = json.dumps({"connections": updated}, ensure_ascii=False, indent=2) + "\n"

    writer = secret_writer or _write_keyring_password
    reader = secret_reader or _read_keyring_password
    deleter = secret_deleter or _delete_keyring_password
    previous_password = reader(name)
    writer(name, password)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="\n", dir=target.parent,
            prefix=target.name + ".", suffix=".tmp", delete=False,
        ) as stream:
            temp_path = Path(stream.name)
            stream.write(serialized)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name != "nt":
            temp_path.chmod(0o600)
        os.replace(temp_path, target)
    except OSError as exc:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            if previous_password is None:
                deleter(name)
            else:
                writer(name, previous_password)
        except Exception as rollback_exc:
            raise ConfigurationError(
                f"Could not save connection profiles to {target}; credential rollback failed for '{name}'. "
                "Check the local credential store before using this connection."
            ) from rollback_exc
        raise ConfigurationError(
            f"Could not save connection profiles to {target}; the previous credential was restored."
        ) from exc
    return target


def connection_profile_exists(
    name: str,
    *,
    config_path: str | Path | None = None,
) -> bool:
    """Return whether a profile alias exists without reading its credential."""
    target = Path(config_path or default_config_path())
    if not target.exists():
        return False
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigurationError(f"Could not read connection profiles from {target}.") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("connections"), list):
        raise ConfigurationError("Connection file must contain a connections list.")
    return any(
        isinstance(item, dict) and item.get("name") == name
        for item in raw["connections"]
    )


def _make_profile(
    name: str,
    values: Mapping[str, Any],
    password: str | None,
) -> ConnectionProfile:
    engine = str(values.get("engine", "")).strip().lower()
    if engine not in _ENGINES:
        raise ConfigurationError(f"Connection '{name}' has an unsupported engine.")
    host = str(values.get("host", "")).strip()
    username = str(values.get("username", "")).strip()
    role = str(values.get("role", "read-only")).strip().lower()
    if not host or not username:
        raise ConfigurationError(f"Connection '{name}' requires host and username.")
    if role not in {"read-only", "read-write"}:
        raise ConfigurationError(f"Connection '{name}' role must be read-only or read-write.")
    if not password:
        raise ConfigurationError(f"No password is available for connection '{name}'.")

    try:
        port_value = values.get("port")
        port = int(_DEFAULT_PORTS[engine] if port_value in (None, "") else port_value)
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(f"Connection '{name}' has an invalid port.") from exc
    if not 1 <= port <= 65535:
        raise ConfigurationError(f"Connection '{name}' port is outside the valid range.")

    database = values.get("database")
    service_name = values.get("service_name")
    if engine == "oracle" and not service_name and not database:
        raise ConfigurationError(f"Oracle connection '{name}' requires service_name.")
    if engine == "postgres" and not database:
        raise ConfigurationError(f"PostgreSQL connection '{name}' requires database.")

    return ConnectionProfile(
        name=name,
        engine=engine,
        host=host,
        port=port,
        username=username,
        password=password,
        database=str(database) if database else None,
        service_name=str(service_name) if service_name else None,
        schema=str(values["schema"]) if values.get("schema") else None,
        role=role,
    )


def _load_profile_file(
    config_path: str | Path,
    secret_reader: Callable[[str], str | None],
) -> list[ConnectionProfile]:
    path = Path(config_path)
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigurationError(f"Could not read connection profiles from {path}.") from exc
    entries = raw.get("connections") if isinstance(raw, dict) else None
    if not isinstance(entries, list):
        raise ConfigurationError("Connection file must contain a connections list.")

    profiles: list[ConnectionProfile] = []
    seen: set[str] = set()
    for item in entries:
        if not isinstance(item, dict) or not item.get("name"):
            raise ConfigurationError("Each connection profile requires a name.")
        name = str(item["name"])
        if name in seen:
            raise ConfigurationError(f"Connection name '{name}' is duplicated.")
        if "password" in item:
            raise ConfigurationError("Passwords must not be stored in connections.json.")
        seen.add(name)
        profiles.append(_make_profile(name, item, secret_reader(name)))
    return profiles


def _env_prefix(alias: str) -> str:
    normalized = re.sub(r"[^A-Z0-9]", "_", alias.upper())
    return f"DB_MCP_{normalized}_"


def _load_environment(environ: Mapping[str, str]) -> list[ConnectionProfile]:
    aliases = [part.strip() for part in environ.get("DB_MCP_CONNECTIONS", "").split(",")]
    aliases = [alias for alias in aliases if alias]
    if len(set(aliases)) != len(aliases):
        raise ConfigurationError("DB_MCP_CONNECTIONS contains duplicate aliases.")

    profiles: list[ConnectionProfile] = []
    for alias in aliases:
        prefix = _env_prefix(alias)
        values = {
            "engine": environ.get(prefix + "ENGINE"),
            "host": environ.get(prefix + "HOST"),
            "port": environ.get(prefix + "PORT"),
            "username": environ.get(prefix + "USERNAME"),
            "database": environ.get(prefix + "DATABASE"),
            "service_name": environ.get(prefix + "SERVICE_NAME"),
            "schema": environ.get(prefix + "SCHEMA"),
            "role": environ.get(prefix + "ROLE", "read-only"),
        }
        profiles.append(_make_profile(alias, values, environ.get(prefix + "PASSWORD")))
    return profiles


def load_connections(
    *,
    mode: str | None = None,
    config_path: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
    secret_reader: Callable[[str], str | None] | None = None,
) -> list[ConnectionProfile]:
    environment = os.environ if environ is None else environ
    selected_mode = (mode or environment.get("DB_MCP_CONFIG_MODE", "both")).strip().lower()
    if selected_mode == "environment":
        return _load_environment(environment)
    if selected_mode == "profile":
        return _load_profile_file(
            config_path or default_config_path(), secret_reader or _read_keyring_password
        )
    if selected_mode == "both":
        profiles = _load_profile_file(
            config_path or default_config_path(), secret_reader or _read_keyring_password
        )
        environment_profiles = _load_environment(environment)
        profile_aliases = {profile.name for profile in profiles}
        duplicate_aliases = profile_aliases.intersection(
            profile.name for profile in environment_profiles
        )
        if duplicate_aliases:
            duplicate = sorted(duplicate_aliases)[0]
            raise ConfigurationError(
                f"Connection '{duplicate}' is defined in both the profile file and environment variables; use a unique alias."
            )
        return profiles + environment_profiles
    raise ConfigurationError("DB_MCP_CONFIG_MODE must be profile, environment, or both.")


def require_write(connection: ConnectionProfile) -> None:
    if connection.role != "read-write":
        raise ConfigurationError(
            f"Connection '{connection.name}' is read-only; choose a writable connection."
        )

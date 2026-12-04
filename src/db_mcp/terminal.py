from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path

_WINDOWS_SAFE_ENVIRONMENT = (
    "PATH",
    "SYSTEMROOT",
    "WINDIR",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "HOMEDRIVE",
    "HOMEPATH",
    "USERNAME",
    "PATHEXT",
    "PSMODULEPATH",
    "COMSPEC",
)


def _configure_command() -> list[str]:
    return [sys.executable, "-m", "db_mcp.cli", "configure"]


def _windows_terminal_environment(project_root: Path) -> dict[str, str]:
    environment = {
        key: os.environ[key]
        for key in _WINDOWS_SAFE_ENVIRONMENT
        if key in os.environ
    }
    environment["DB_MCP_PROJECT_ROOT"] = str(project_root)
    return environment


def _windows_terminal_command() -> list[str]:
    python_executable = sys.executable.replace("'", "''")
    command = f"& '{python_executable}' -m db_mcp.cli configure"
    return ["powershell.exe", "-NoExit", "-Command", command]


def _applescript_string(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def _launch_windows(project_root: Path, environment: dict[str, str]) -> None:
    subprocess.Popen(
        _windows_terminal_command(),
        cwd=str(project_root),
        env=environment,
        creationflags=subprocess.CREATE_NEW_CONSOLE,
        close_fds=True,
    )


def _macos_terminal_script(project_root: str, python_executable: str) -> str:
    command = " && ".join(
        (
            f"cd {shlex.quote(project_root)}",
            "env -i PATH=\"$PATH\" HOME=\"$HOME\" TMPDIR=\"${TMPDIR:-/tmp}\" "
            "LANG=\"${LANG:-}\" LC_ALL=\"${LC_ALL:-}\" "
            f"DB_MCP_PROJECT_ROOT={shlex.quote(project_root)} "
            f"{shlex.join([python_executable, '-m', 'db_mcp.cli', 'configure'])}",
        )
    )
    return "\n".join(
        (
            'tell application "Terminal"',
            "activate",
            f"do script {_applescript_string(command)}",
            "end tell",
        )
    )


def _launch_macos(project_root: Path) -> None:
    script = _macos_terminal_script(str(project_root), sys.executable)
    subprocess.run(
        ["osascript", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )


def _manual_command(project_root: Path) -> str:
    command = _configure_command()
    if sys.platform == "win32":
        escaped_root = str(project_root).replace("'", "''")
        escaped_python = sys.executable.replace("'", "''")
        return f"Set-Location -LiteralPath '{escaped_root}'; & '{escaped_python}' -m db_mcp.cli configure"
    return f"cd {shlex.quote(str(project_root))} && {shlex.join(command)}"


def open_connection_setup_terminal(project_root: Path) -> dict[str, str]:
    """Open the fixed profile wizard in a visible native terminal."""
    project_root = Path(project_root).expanduser().resolve()
    platform = (
        "windows" if sys.platform == "win32" else "macos" if sys.platform == "darwin" else sys.platform
    )

    try:
        if sys.platform == "win32":
            _launch_windows(project_root, _windows_terminal_environment(project_root))
        elif sys.platform == "darwin":
            _launch_macos(project_root)
        else:
            raise OSError(
                "Native terminal launch is supported on Windows and macOS only; use the manual command."
            )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "status": "error",
            "platform": platform,
            "project_root": str(project_root),
            "message": (
                f"Could not open the visible setup terminal: {exc}. "
                "Use the manual command if needed."
            ),
            "manual_command": _manual_command(project_root),
        }

    return {
        "status": "launched",
        "platform": platform,
        "project_root": str(project_root),
        "message": (
            "A visible terminal was opened for profile setup. The connection is not saved "
            "until the user completes the wizard."
        ),
    }

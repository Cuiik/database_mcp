from __future__ import annotations

import ctypes
import os
from ctypes import wintypes


def has_bridge_ancestor() -> bool:
    """Check the Windows process ancestry without relying on forwarded Codex variables."""
    if os.name != "nt":
        return False

    class ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        snapshot_fn = kernel.CreateToolhelp32Snapshot
        snapshot_fn.argtypes = [wintypes.DWORD, wintypes.DWORD]
        snapshot_fn.restype = wintypes.HANDLE
        first = kernel.Process32FirstW
        next_entry = kernel.Process32NextW
        for fn in (first, next_entry):
            fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
            fn.restype = wintypes.BOOL
        close = kernel.CloseHandle
        close.argtypes = [wintypes.HANDLE]
        close.restype = wintypes.BOOL
        snapshot = snapshot_fn(0x00000002, 0)  # TH32CS_SNAPPROCESS
        if snapshot == ctypes.c_void_p(-1).value:
            return False
        entries: dict[int, tuple[int, str]] = {}
        try:
            entry = ProcessEntry()
            entry.dwSize = ctypes.sizeof(entry)
            available = first(snapshot, ctypes.byref(entry))
            while available:
                entries[entry.th32ProcessID] = (entry.th32ParentProcessID, entry.szExeFile.lower())
                available = next_entry(snapshot, ctypes.byref(entry))
        finally:
            close(snapshot)
        pid = os.getpid()
        visited: set[int] = set()
        while pid in entries and pid not in visited:
            visited.add(pid)
            pid, name = entries[pid]
            if name == "yonyoubridge.exe":
                return True
    except (OSError, AttributeError, ValueError):
        return False
    return False

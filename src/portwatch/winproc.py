"""Tabella dei processi di Windows, letta con una sola interrogazione del sistema.

`psutil` la ripete per ogni processo quando legge stato e padre (e ora di avvio dei processi
protetti): con centinaia di processi costa secondi.
"""

import ctypes
from ctypes import wintypes
from typing import NamedTuple

_SYSTEM_PROCESS_INFORMATION = 5
_LENGTH_MISMATCH = 0xC0000004
_WAITING, _SUSPENDED = 5, 5  # ThreadState e WaitReason di un thread sospeso
_EPOCH = 116_444_736_000_000_000  # 1/1/1970 in intervalli di 100 ns dal 1601


class Entry(NamedTuple):
    ppid: int
    created: float  # secondi dal 1970
    suspended: bool


class _UnicodeString(ctypes.Structure):
    _fields_ = [("length", wintypes.USHORT), ("maximum", wintypes.USHORT),
                ("buffer", ctypes.c_void_p)]


class _Process(ctypes.Structure):
    """SYSTEM_PROCESS_INFORMATION; subito dopo ci sono i suoi thread."""

    _fields_ = [
        ("next_offset", wintypes.ULONG),
        ("threads", wintypes.ULONG),
        ("_counters", ctypes.c_int64 * 3),
        ("created", ctypes.c_int64),
        ("_times", ctypes.c_int64 * 2),
        ("_name", _UnicodeString),
        ("_priority", wintypes.LONG),
        ("pid", ctypes.c_void_p),
        ("parent", ctypes.c_void_p),
        ("_handles", wintypes.ULONG * 2),
        ("_key", ctypes.c_size_t),
        ("_virtual", ctypes.c_size_t * 2),
        ("_faults", wintypes.ULONG),
        ("_memory", ctypes.c_size_t * 9),
        ("_io", ctypes.c_int64 * 6),
    ]


class _Thread(ctypes.Structure):
    """SYSTEM_THREAD_INFORMATION."""

    _fields_ = [
        ("_times", ctypes.c_int64 * 3),
        ("_wait_time", wintypes.ULONG),
        ("_start", ctypes.c_void_p),
        ("_ids", ctypes.c_void_p * 2),
        ("_priorities", wintypes.LONG * 2),
        ("_switches", wintypes.ULONG),
        ("state", wintypes.ULONG),
        ("wait_reason", wintypes.ULONG),
    ]


def _query():
    """Copia della tabella dei processi del kernel; None se non leggibile."""
    query = ctypes.WinDLL("ntdll").NtQuerySystemInformation
    query.restype = wintypes.ULONG
    query.argtypes = [ctypes.c_int, ctypes.c_void_p, wintypes.ULONG,
                      ctypes.POINTER(wintypes.ULONG)]
    size, needed = 1 << 20, wintypes.ULONG()
    for _ in range(5):
        buffer = ctypes.create_string_buffer(size)
        status = query(_SYSTEM_PROCESS_INFORMATION, buffer, size, ctypes.byref(needed))
        if status == 0:
            return buffer
        if status != _LENGTH_MISMATCH:
            return None
        size = max(size * 2, needed.value + (1 << 16))  # nel frattempo l'elenco può crescere
    return None


def process_table():
    """{pid: Entry} di tutti i processi; vuoto se l'interrogazione fallisce."""
    buffer = _query()
    if buffer is None:
        return {}
    table, offset = {}, 0
    while True:
        proc = _Process.from_buffer(buffer, offset)
        threads = (_Thread * proc.threads).from_buffer(buffer, offset + ctypes.sizeof(_Process))
        table[proc.pid or 0] = Entry(
            proc.parent or 0,
            (proc.created - _EPOCH) / 1e7 if proc.created else 0.0,
            bool(proc.threads) and all(
                t.state == _WAITING and t.wait_reason == _SUSPENDED for t in threads),
        )
        if not proc.next_offset:
            return table
        offset += proc.next_offset

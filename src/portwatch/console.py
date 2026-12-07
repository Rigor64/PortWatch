"""Messaggi all'utente quando l'eseguibile Windows gira senza finestra della console."""

import sys

from .system import IS_WIN, ME

_MB_ICONERROR = 0x10


def attach():
    """Se l'eseguibile senza finestra parte da un terminale, scrive lì. True se collegato."""
    if not IS_WIN or (sys.stdout and sys.stderr):
        return False
    import ctypes

    # il padre è l'avviatore di PyInstaller, senza console: il terminale è quello che lo precede
    if not any(ctypes.windll.kernel32.AttachConsole(p.pid) for p in ME.parents()[:2]):
        return False
    try:
        out = open("CONOUT$", "w", encoding="utf-8", buffering=1)  # noqa: SIM115
    except OSError:
        detach()
        return False
    sys.stdout = sys.stdout or out  # un output rediretto su file resta tale
    sys.stderr = sys.stderr or out
    return True


def detach():
    """Lascia il terminale: chiuderlo, o premervi Ctrl+C, non deve spegnere PortWatch."""
    import ctypes

    sys.stdout = sys.stderr = None
    ctypes.windll.kernel32.FreeConsole()


def fail(message):
    """Esce con un errore, in una finestra se non c'è un terminale."""
    if IS_WIN and sys.stderr is None:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "PortWatch", _MB_ICONERROR)
    sys.exit(message)

"""Disinstallazione della copia installata su Linux da packaging/linux/install.sh.

Toglie quello che install.sh ha copiato; impostazioni e log in ~/.portwatch restano.
"""

import http.client
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from . import instance, updates
from .system import HOME, IS_LINUX, is_elevated

QUESTION = "Disinstallare PortWatch? Impostazioni e log in ~/.portwatch restano."
DONE = "PortWatch è stato disinstallato."


def _program():
    return Path(HOME) / ".local" / "bin" / "portwatch"


def _data():
    return Path(os.environ.get("XDG_DATA_HOME") or Path(HOME) / ".local" / "share")


def blocked():
    """Perché questa copia non si può disinstallare, o stringa vuota."""
    if not IS_LINUX:
        return "La disinstallazione è disponibile solo su Linux: spegni PortWatch ed elimina il file."
    if is_elevated():
        return "Disinstalla PortWatch come utente normale, senza sudo."
    program = _program()
    if not getattr(sys, "frozen", False) or updates.executable() != Path(os.path.realpath(program)):
        return f"Questa non è la copia installata in {program}: non c'è nulla da disinstallare."
    return ""


def installed_files():
    data = _data()
    return [_program(), data / "applications" / "portwatch.desktop",
            *data.glob("icons/hicolor/*/apps/portwatch.png")]


def _terminal():
    return sys.stdin is not None and sys.stdin.isatty()


def _dialog(kind, text):
    """Mostra una finestra (`question` o `info`). Ritorna l'esito, o None se non ci sono finestre."""
    if shutil.which("zenity"):
        args = ["zenity", f"--{kind}", "--title=PortWatch", f"--text={text}", "--no-markup"]
    elif shutil.which("kdialog"):
        args = ["kdialog", "--title", "PortWatch",
                "--yesno" if kind == "question" else "--msgbox", text]
    else:
        return None
    return subprocess.run(args, stdin=subprocess.DEVNULL, check=False).returncode == 0


def _confirm():
    if _terminal():
        try:
            return input(f"{QUESTION} [s/N] ").strip().lower() in ("s", "si", "sì")
        except (EOFError, KeyboardInterrupt):
            return False
    return bool(_dialog("question", QUESTION))  # senza modo di chiedere non si rimuove nulla


def _tell(text):
    print(text, flush=True)
    if not _terminal():
        _dialog("info", text)


def stop_running():
    """Spegne il PortWatch dell'utente, se è attivo."""
    url = instance.running_url()
    if not url:
        return
    parts = urlsplit(url)
    conn = http.client.HTTPConnection("127.0.0.1", parts.port, timeout=8)
    try:
        conn.request("POST", "/api/shutdown", body=b"{}",
                     headers={"X-Token": parts.fragment.removeprefix("t="),
                              "Content-Type": "application/json"})
        conn.getresponse().read()
    except (OSError, http.client.HTTPException):
        pass  # un PortWatch che non risponde non impedisce di rimuovere i file
    finally:
        conn.close()


def run():
    """Chiede conferma e disinstalla. Ritorna il codice di uscita."""
    reason = blocked()
    if reason:
        _tell(reason)
        return 1
    if not _confirm():
        print("Disinstallazione annullata.", flush=True)
        return 1
    stop_running()
    try:
        for file in installed_files():
            file.unlink(missing_ok=True)
    except OSError as e:
        _tell(f"Disinstallazione non completata: {e}")
        return 1
    _tell(DONE)
    return 0

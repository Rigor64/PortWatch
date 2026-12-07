"""Istanza già attiva: un secondo avvio riapre la sua pagina invece di crearne un'altra.

Il file contiene l'indirizzo col token, leggibile solo dall'utente. Un programma normale non deve
poter leggere il token di un PortWatch amministratore: root usa un file in /run, leggibile solo da
root; su Windows, con privilegi elevati, il file non si usa.
"""

import http.client
import os
from pathlib import Path
from urllib.parse import urlsplit

from .system import DATA_DIR, IS_LINUX, OWNER, is_elevated

FILE = DATA_DIR / "instance"
ROOT_FILE = Path("/run/portwatch") / f"instance-{OWNER.pw_uid if OWNER else 0}"


def _file():
    if not is_elevated():
        return FILE
    return ROOT_FILE if IS_LINUX else None


def _read():
    file = _file()
    try:
        return file.read_text(encoding="utf-8") if file else ""
    except (OSError, UnicodeDecodeError):
        return ""


def running_url():
    """Indirizzo dell'istanza attiva, o None."""
    url = _read()
    try:
        parts = urlsplit(url)
        if parts.hostname != "127.0.0.1" or not parts.port:
            return None
        # l'altra istanza può essere ancora in avvio: le si lascia il tempo di rispondere
        conn = http.client.HTTPConnection("127.0.0.1", parts.port, timeout=8)
        try:
            conn.request("GET", "/api/ping", headers={"X-Token": parts.fragment.removeprefix("t=")})
            return url if conn.getresponse().status == 200 else None
        finally:
            conn.close()
    except (OSError, ValueError, http.client.HTTPException):
        return None


def register(url):
    file = _file()
    if not file:
        return
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.unlink(missing_ok=True)  # ricreato, per avere sempre i permessi giusti
        with open(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w",
                  encoding="utf-8") as f:
            f.write(url)
    except OSError:
        pass  # senza file si perde solo la riapertura della pagina


def unregister(url):
    file = _file()
    if file and _read() == url:  # nel frattempo può essersi registrata un'altra istanza
        try:
            file.unlink(missing_ok=True)
        except OSError:
            pass

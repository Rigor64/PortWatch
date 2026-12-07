"""Funzioni di base condivise: piattaforma, percorsi, comandi esterni, testo."""

import os
import re
import subprocess
import sys
from pathlib import Path

import psutil

IS_WIN = os.name == "nt"
IS_LINUX = sys.platform.startswith("linux")


def invoking_user():
    """Chi ha avviato PortWatch con pkexec o sudo (voce di `pwd`), altrimenti None."""
    if IS_WIN or os.geteuid() != 0:
        return None
    import pwd

    try:
        uid = int(os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID") or 0)
        return pwd.getpwuid(uid) if uid else None
    except (ValueError, KeyError, OverflowError):
        return None


# come root tramite sudo o pkexec, progetti e cartelle restano quelli dell'utente
OWNER = invoking_user()
HOME = os.path.normpath(OWNER.pw_dir if OWNER else str(Path.home()))
DATA_DIR = Path(HOME) / ".portwatch"
LOG_DIR = DATA_DIR / "logs"

ME = psutil.Process()
ME_USER = OWNER.pw_name if OWNER else ME.username()

_SECRET_FLAG = re.compile(
    r"(?i)^(--?[\w-]*(?:password|passwd|secret|token|api[-_]?key)[\w-]*)(=.*)?$"
)
_SECRET_ENV = re.compile(r"(?i)^([\w]*(?:PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY)[\w]*=).+")
_URL_CREDS = re.compile(r"([a-zA-Z][\w+.-]*://)[^/\s@]+@")


def is_elevated():
    """True se il programma gira come amministratore / root."""
    if IS_WIN:
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except (AttributeError, OSError):
            return False
    return os.geteuid() == 0


def as_owner():
    """Opzioni di subprocess per lasciare i privilegi di root e agire come l'utente."""
    if not OWNER:
        return {}
    return {"user": OWNER.pw_uid, "group": OWNER.pw_gid,
            "extra_groups": os.getgrouplist(OWNER.pw_name, OWNER.pw_gid)}


def restart_allowed():
    """Su Windows un servizio riavviato da un amministratore diventerebbe amministratore."""
    return not (IS_WIN and is_elevated())


def restore_env():
    """Toglie dall'ambiente le librerie dell'eseguibile PyInstaller, da chiamare all'avvio.

    Browser, comandi esterni e servizi riavviati devono usare le librerie del sistema.
    """
    if getattr(sys, "frozen", False) and not IS_WIN:
        original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        if original is None:
            os.environ.pop("LD_LIBRARY_PATH", None)
        else:
            os.environ["LD_LIBRARY_PATH"] = original


def run_cmd(args, timeout=15):
    """Esegue un comando di sola lettura. Ritorna (codice, stdout, stderr); codice None se assente."""
    kw = {}
    if IS_WIN:
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        r = subprocess.run(
            args,
            capture_output=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            check=False,
            **kw,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return None, "", str(e)
    return r.returncode, _decode(r.stdout), _decode(r.stderr)


def _decode(data):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("oem" if IS_WIN else "latin-1", errors="replace")


def same_or_inside(path, parent):
    a, b = os.path.normcase(path), os.path.normcase(parent)
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


def short_path(p):
    p = p or ""
    head, tail = p[:len(HOME)], p[len(HOME):]
    # su Windows la lettera del disco può arrivare minuscola
    if os.path.normcase(head) == os.path.normcase(HOME) and tail[:1] in ("", "/", os.sep):
        return "~" + tail
    return p


def redact_url(s):
    """Nasconde utente e password dentro un URL."""
    return _URL_CREDS.sub(r"\1***@", s or "")


def redact_args(args):
    """Nasconde password e token passati sulla riga di comando."""
    out, hide_next = [], False
    for a in args:
        if hide_next and not a.startswith("-"):
            out.append("***")
            hide_next = False
            continue
        hide_next = False
        flag = _SECRET_FLAG.match(a)
        if flag:
            if flag.group(2):
                a = f"{flag.group(1)}=***"
            else:
                hide_next = True
        else:
            a = redact_url(_SECRET_ENV.sub(r"\1***", a))
        out.append(a)
    return out


def pretty_cmd(cmdline, fallback="?", limit=140):
    if not cmdline:
        return fallback or "?"
    out = []
    for a in redact_args(cmdline):
        a = a.replace(HOME, "~")
        if len(a) > 38 and "://" not in a and ("/" in a or "\\" in a):
            a = "…/" + re.split(r"[\\/]", a.rstrip("/\\"))[-1]
        out.append(a)
    s = " ".join(out)
    return s if len(s) <= limit else s[: limit - 1] + "…"

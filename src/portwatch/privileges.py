"""Tipo di utente e avvio come amministratore.

La preferenza è un file vuoto in ~/.portwatch. Se i permessi vengono negati si prosegue come
utente standard: PortWatch deve funzionare con i privilegi che l'utente ha.
"""

import os
import re
import shutil
import subprocess
import sys

from .system import DATA_DIR, IS_WIN, ME_USER, OWNER, as_owner, is_elevated
from .updates import RESTART_CODE

FLAG = DATA_DIR / "admin"
RESTART = "restart"  # esito di elevate(): aggiornato, da riavviare
_URL = re.compile(r"http://127\.0\.0\.1:\d+/\S+")


def describe():
    """Utente e permessi da mostrare nell'interfaccia."""
    elevated = is_elevated()
    role = ("amministratore" if IS_WIN else "root") if elevated else "utente standard"
    return {"name": ME_USER.rsplit("\\", 1)[-1], "role": role, "elevated": elevated}


def starts_as_admin():
    return FLAG.exists()


def set_start_as_admin(on):
    """Salva la preferenza. Solleva OSError se non ci riesce."""
    if OWNER:  # root non scrive nella cartella dell'utente: lo fa un processo dell'utente
        script = 'mkdir -p "$1" && : > "$2"' if on else 'rm -f "$2"'
        done = subprocess.run(["/bin/sh", "-c", script, "sh", str(FLAG.parent), str(FLAG)],
                              cwd="/", stdin=subprocess.DEVNULL, capture_output=True, check=False,
                              **as_owner())
        if done.returncode:
            raise OSError(done.stderr.decode(errors="replace").strip())
    elif on:
        FLAG.parent.mkdir(parents=True, exist_ok=True)
        FLAG.touch()
    else:
        FLAG.unlink(missing_ok=True)


def _command(args):
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    # -B: niente __pycache__ di root tra i sorgenti
    return [sys.executable, "-B", "-m", "portwatch", *args]


def elevate(args, on_url):
    """Avvia PortWatch come amministratore.

    Ritorna False se i permessi non sono stati concessi, RESTART se va riavviato.
    """
    return _elevate_windows(args) if IS_WIN else _elevate_unix(args, on_url)


def _elevate_windows(args):
    import ctypes

    program, *rest = _command(args)
    # il nuovo eseguibile deve estrarre i propri file, non usare quelli di questo processo
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    try:
        return ctypes.windll.shell32.ShellExecuteW(
            None, "runas", program, subprocess.list2cmdline(rest), None, 1) > 32
    finally:
        del os.environ["PYINSTALLER_RESET_ENVIRONMENT"]


def _elevation_tool():
    """sudo se c'è un terminale in cui scrivere la password, altrimenti la finestra di polkit."""
    terminal = sys.stdin is not None and sys.stdin.isatty()
    for name in ("sudo", "pkexec") if terminal else ("pkexec",):
        found = shutil.which(name)
        if found:
            return found
    return None


def _elevate_unix(args, on_url):
    """Resta in attesa del processo di root: il browser va aperto da qui, come utente."""
    tool = _elevation_tool()
    if not tool:
        return False
    started = False
    try:
        child = subprocess.Popen([tool, *_command([*args, "--no-open", "--launched"])], stdout=subprocess.PIPE,
                                 encoding="utf-8", errors="replace")
    except OSError:
        return False
    try:
        for line in child.stdout:
            print(line, end="", flush=True)
            url = _URL.search(line)
            if url and not started:
                started = True
                on_url(url.group())
        child.wait()
    except KeyboardInterrupt:  # Ctrl+C arriva anche al processo di root
        child.wait()
        return True
    return RESTART if started and child.returncode == RESTART_CODE else started

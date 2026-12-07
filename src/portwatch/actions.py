"""Azioni sui servizi: pausa, ripresa, riavvio e chiusura dell'intero albero di processi."""

import os
import re
import shutil
import subprocess
import time

import psutil

from .processes import is_console_host
from .state import STATE
from .system import (
    IS_WIN,
    LOG_DIR,
    ME,
    ME_USER,
    OWNER,
    as_owner,
    restart_allowed,
    short_path,
)

ACTIONS = ("pause", "resume", "restart", "kill")


class Fail(Exception):
    """Errore previsto, da mostrare all'utente."""


def run(action, sid):
    if action not in ACTIONS:
        raise Fail("Azione sconosciuta.")
    _, targets = STATE.get(fresh=True)
    target = targets.get(sid)
    if not target:
        raise Fail("Il servizio non esiste più (già chiuso o PID cambiato). Aggiorna la lista.")
    if target["readonly"]:
        raise Fail(f"{target['readonly']}: sola lettura.")
    root = target["proc"]
    try:
        if not root.is_running():
            raise Fail("Il processo è già terminato.")
        # le console nascoste non si toccano: Windows le chiude insieme al programma
        tree = [root, *(p for p in root.children(recursive=True) if not _is_idle_console(p))]
    except psutil.NoSuchProcess:
        raise Fail("Il processo è già terminato.") from None
    _check_allowed(tree)

    if action == "pause":
        return _signal(tree, "suspend", "In pausa")
    if action == "resume":
        return _signal(tree, "resume", "Ripreso")
    if action == "kill":
        survivors = terminate_tree(tree)
        if survivors:
            raise Fail(f"{len(survivors)} processi non si sono chiusi.")
        return {"msg": f"Chiuso ({len(tree)} processi)."}
    return _restart(root, tree, target["ports"])


def _is_idle_console(p):
    try:
        return is_console_host(p.name()) and not p.children()
    except psutil.Error:
        return False


def _check_allowed(tree):
    if ME.pid in {p.pid for p in tree}:
        raise Fail("Questo servizio contiene PortWatch stesso: rifiutato.")
    for p in tree:
        try:
            owner = p.username()
        except psutil.NoSuchProcess:
            continue
        except psutil.Error:
            raise Fail("Il servizio contiene processi non ispezionabili: rifiutato.") from None
        if owner != ME_USER:
            raise Fail("Il servizio contiene processi di un altro utente: rifiutato.")


def _signal(tree, method, label):
    done = 0
    for p in tree:
        try:
            getattr(p, method)()
            done += 1
        except psutil.Error:
            pass
    if done < len(tree):
        raise Fail(f"{label} solo parzialmente: {done} processi su {len(tree)}.")
    return {"msg": f"{label} ({done} processi)."}


def terminate_tree(tree, timeout=4.0):
    """Chiude i processi con le buone, poi con la forza. Ritorna i sopravvissuti."""
    for p in tree:  # un processo sospeso non gestisce SIGTERM finché non riparte
        try:
            p.resume()
        except psutil.Error:
            pass
    for p in tree:
        try:
            p.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(tree, timeout=timeout)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass
    return [p for p in psutil.wait_procs(alive, timeout=2)[1] if not _is_zombie(p)]


def _is_zombie(p):
    """Terminato ma non ancora raccolto dal padre (Linux): non occupa più né porte né memoria."""
    try:
        return p.status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True
    except psutil.Error:
        return False


def wait_ports_free(ports, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            busy = {c.laddr[1] for c in psutil.net_connections("inet")
                    if c.status == psutil.CONN_LISTEN and c.laddr}
        except (psutil.AccessDenied, OSError):
            time.sleep(1.2)
            return
        if not busy & set(ports):
            return
        time.sleep(0.25)


def find_program(arg0, cwd, path):
    """Percorso eseguibile di `arg0`, risolto rispetto alla cartella del processo originale."""
    if os.path.dirname(arg0):
        full = os.path.join(cwd, arg0)
        return full if os.path.isfile(full) else shutil.which(full)
    return shutil.which(arg0, path=path)


def _start(command, log, **kw):
    """Avvia un servizio con l'output in `log`, sempre con i privilegi dell'utente."""
    if OWNER:  # anche cartella e log si creano dopo aver lasciato i privilegi di root
        script = 'mkdir -p "$1"; exec >>"$2" 2>&1; shift 2; exec "$@"'
        return subprocess.Popen(
            ["/bin/sh", "-c", script, "sh", str(log.parent), str(log), *command],
            stdout=subprocess.DEVNULL, **kw, **as_owner())
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as out:
        return subprocess.Popen(command, stdout=out, **kw)


def _restart(root, tree, ports):
    if not restart_allowed():
        raise Fail("Il servizio riavviato diventerebbe amministratore: "
                   "per riavviarlo apri PortWatch come utente standard.")
    try:
        cmd, cwd = root.cmdline(), root.cwd()
    except psutil.Error as e:
        raise Fail(f"Impossibile leggere comando o cartella del processo: {e}") from None
    try:
        env = root.environ()
    except (psutil.Error, OSError):
        env = dict(os.environ)
    program = cmd and find_program(cmd[0], cwd, env.get("PATH") or env.get("Path"))
    if not program:
        raise Fail("Comando non ricostruibile (il programma ha cambiato il proprio nome): "
                   "non lo chiudo.")
    if terminate_tree(tree):
        raise Fail("Alcuni processi non si sono chiusi: riavvio annullato.")
    wait_ports_free(ports)

    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(cmd[0]))[:30]
    log = LOG_DIR / f"{safe}-{int(time.time())}.log"
    kw = {"cwd": cwd, "env": env, "stdin": subprocess.DEVNULL, "stderr": subprocess.STDOUT}
    if IS_WIN:
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    else:
        kw["start_new_session"] = True
    try:
        new = _start([program, *cmd[1:]], log, **kw)
    except OSError as e:
        raise Fail(f"Chiuso, ma il riavvio è fallito: {e}") from None
    return {"msg": f"Riavviato (nuovo PID {new.pid}). Output in {short_path(str(log))}"}

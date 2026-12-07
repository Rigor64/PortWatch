"""Aggiornamenti dalle release di GitHub: controllo, installazione e riavvio.

Si contatta GitHub solo quando l'utente lo chiede. Cambia soltanto l'eseguibile: le impostazioni
sono in ~/.portwatch e nel browser. Il nuovo file sostituisce il vecchio solo se l'impronta
SHA-256 corrisponde e il programma si avvia.
"""

import hashlib
import io
import json
import os
import platform
import re
import ssl
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import __version__
from .system import IS_LINUX, IS_WIN, OWNER, as_owner, is_elevated

REPO = "Rigor64/PortWatch"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
MAX_SIZE = 200 * 1024 * 1024
RESTART_CODE = 75  # uscita del processo di root: "riavviami", letta da chi lo ha aperto
# certificati delle distribuzioni che non usano il percorso predefinito di OpenSSL
CA_FILES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
            "/etc/ssl/ca-bundle.pem")
_INSTALL = """
trap 'rm -f "$1"' EXIT
cat > "$1" && chmod 755 "$1" && "$1" --version > /dev/null && mv -f "$1" "$2"
"""

_lock = threading.Lock()
launched = False  # root aperto da un PortWatch dell'utente, che lo riavvierà


class Fail(Exception):
    """Errore previsto, da mostrare all'utente."""


def parse_version(text):
    found = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(map(int, found.groups())) if found else None


def asset_name():
    if IS_WIN:
        return "portwatch.exe"
    return f"portwatch-linux-{platform.machine()}.tar.gz"


def executable():
    return Path(os.path.realpath(sys.executable))


def blocked():
    """Perché questa copia non si può aggiornare da sola, o stringa vuota."""
    if not getattr(sys, "frozen", False):
        return "PortWatch è avviato dal codice sorgente: aggiornalo con git."
    if not (IS_WIN or IS_LINUX):
        return "Aggiornamento automatico non disponibile su questo sistema."
    folder = executable().parent
    if not os.access(folder, os.W_OK):
        return f"Il tuo utente non può scrivere in {folder}."
    if IS_LINUX and is_elevated() and not _root_folder(folder):
        # root non deve rieseguire da sé, senza password, un file che l'utente può modificare
        if not launched:
            return "Con sudo non si può aggiornare: apri PortWatch normalmente o con --admin."
        if folder.stat().st_uid != OWNER.pw_uid:
            return f"La cartella {folder} è di un altro utente."
    return ""


def _root_folder(folder):
    info = folder.stat()
    return info.st_uid == 0 and not info.st_mode & 0o022


def _context():
    context = ssl.create_default_context()
    if IS_LINUX and not context.cert_store_stats()["x509_ca"]:
        for file in filter(os.path.isfile, CA_FILES):
            context.load_verify_locations(file)
            break
    return context


def _fetch(url, limit):
    request = urllib.request.Request(url, headers={"User-Agent": "PortWatch"})
    try:
        with urllib.request.urlopen(request, timeout=30, context=_context()) as response:
            data = response.read(limit + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise Fail("Nessuna versione pubblicata.") from None
        raise Fail(f"GitHub ha risposto con un errore ({e.code}). Riprova più tardi.") from None
    except (OSError, ValueError) as e:
        raise Fail(f"GitHub non è raggiungibile: {getattr(e, 'reason', e)}") from None
    if len(data) > limit:
        raise Fail("File troppo grande: aggiornamento annullato.")
    return data


def _latest():
    try:
        release = json.loads(_fetch(API, 4 * 1024 * 1024))
        version = parse_version(release["tag_name"])
        assets = {a["name"]: a for a in release["assets"]}
    except (ValueError, KeyError, TypeError):
        raise Fail("Risposta di GitHub non riconosciuta.") from None
    if not version:
        raise Fail("Risposta di GitHub non riconosciuta.")
    return version, assets.get(asset_name())


def check():
    version, asset = _latest()
    newer = version > (parse_version(__version__) or (0, 0, 0))
    reason = blocked()
    if newer and not reason and not asset:
        reason = "Questa versione non è disponibile per il tuo sistema."
    return {"latest": ".".join(map(str, version)), "available": newer, "blocked": reason}


def install():
    """Scarica e installa l'ultima versione. Il riavvio spetta a chi chiama."""
    if not _lock.acquire(blocking=False):
        raise Fail("Aggiornamento già in corso.")
    try:
        if reason := blocked():
            raise Fail(reason)
        version, asset = _latest()
        if version <= (parse_version(__version__) or (0, 0, 0)):
            raise Fail("PortWatch è già aggiornato.")
        if not asset:
            raise Fail("Questa versione non è disponibile per il tuo sistema.")
        _replace(_program(_download(asset)))
    finally:
        _lock.release()


def _download(asset):
    url, digest = str(asset.get("browser_download_url")), asset.get("digest")
    if not url.startswith(DOWNLOADS) or not digest:
        raise Fail("File della release non verificabile: aggiornamento annullato.")
    data = _fetch(url, MAX_SIZE)
    if digest != f"sha256:{hashlib.sha256(data).hexdigest()}":
        raise Fail("Il file scaricato è danneggiato: aggiornamento annullato.")
    return data


def _program(data):
    """Il contenuto dell'eseguibile; su Linux è dentro l'archivio."""
    if IS_WIN:
        return data
    name = asset_name().removesuffix(".tar.gz")
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            return archive.extractfile(f"{name}/portwatch").read()
    except (tarfile.TarError, KeyError, AttributeError, OSError, EOFError):
        raise Fail("Archivio della release non valido: aggiornamento annullato.") from None


def _clean_env():
    """Il nuovo eseguibile deve estrarre i propri file, non usare quelli di questo processo."""
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def _replace(program):
    target = executable()
    try:
        if IS_WIN:
            _replace_windows(program, target)
        else:
            _replace_unix(program, target)
    except (OSError, subprocess.SubprocessError) as e:
        raise Fail(f"Aggiornamento non riuscito, resta la versione attuale: {e}") from None


def _replace_unix(program, target):
    # nella cartella dell'utente scrive un processo dell'utente, mai root
    user = {} if _root_folder(target.parent) else as_owner()
    new = target.with_name(f".{target.name}.new")
    done = subprocess.run(["/bin/sh", "-c", _INSTALL, "sh", str(new), str(target)], input=program,
                          capture_output=True, timeout=120, cwd="/", env=_clean_env(),
                          check=False, **user)
    if done.returncode:
        lines = done.stderr.decode(errors="replace").strip().splitlines()
        raise OSError(lines[-1] if lines else "la nuova versione non si avvia")


def _old(target):
    return target.with_name(f"{target.stem}.old.exe")


def _replace_windows(program, target):
    # un eseguibile in uso non si può sovrascrivere, ma si può rinominare
    new, old = target.with_name(f"{target.stem}.new.exe"), _old(target)
    try:
        new.write_bytes(program)
        if subprocess.run([str(new), "--version"], stdin=subprocess.DEVNULL, capture_output=True,
                          timeout=120, env=_clean_env(), check=False).returncode:
            raise OSError("la nuova versione non si avvia")
        old.unlink(missing_ok=True)
        target.rename(old)
        try:
            new.rename(target)
        except OSError:
            old.rename(target)
            raise
    finally:
        try:
            new.unlink(missing_ok=True)
        except OSError:
            pass


def remove_old(attempts=10):
    """Su Windows elimina la versione precedente, appena il suo processo è terminato."""
    if not IS_WIN or not getattr(sys, "frozen", False):
        return
    for _ in range(attempts):
        try:
            return _old(executable()).unlink(missing_ok=True)
        except OSError:
            time.sleep(1)


def how_it_reopens():
    if launched:
        return "password"
    return "terminal" if OWNER else "browser"  # con sudo il browser non si apre


def relaunch(args):
    """Avvia la nuova versione al posto di questa, con gli stessi privilegi."""
    program = str(executable())
    if IS_WIN:
        subprocess.Popen([program, *args], env=_clean_env())
    else:
        os.execve(program, [program, *args], _clean_env())

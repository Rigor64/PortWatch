"""Server HTTP locale: file dell'interfaccia e API protette da token."""

import json
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import urlparse

from . import actions, privileges, updates
from .state import SECURITY, STATE
from .system import IS_WIN

TOKEN = secrets.token_urlsafe(24)
MAX_BODY = 4096
MAX_DISCARD = 65536
HOME_PAGE = "/dashboard"
STATIC = {
    HOME_PAGE: ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/theme.js": ("theme.js", "text/javascript"),
    "/door.png": ("door.png", "image/png"),
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
    "/icon-16.png": ("icon-16.png", "image/png"),
    "/icon-32.png": ("icon-32.png", "image/png"),
    "/icon-180.png": ("icon-180.png", "image/png"),
    "/icon-192.png": ("icon-192.png", "image/png"),
}
CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def asset(name):
    return resources.files("portwatch").joinpath("web", name).read_bytes()


class Handler(BaseHTTPRequestHandler):
    server_version = "PortWatch"

    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json", headers=()):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, payload):
        self._send(code, json.dumps(payload, default=str))

    def _host_ok(self):
        # blocca il DNS rebinding: si risponde solo se chiamati col nome locale
        return self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

    def _token_ok(self):
        given = self.headers.get("X-Token", "")
        return secrets.compare_digest(given.encode(), TOKEN.encode())

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, "host non consentito", "text/plain")
        url = urlparse(self.path)
        if url.path == "/":  # il browser conserva il frammento col token nel reindirizzamento
            return self._send(302, b"", "text/plain", [("Location", HOME_PAGE)])
        if url.path in STATIC:  # file senza dati: il token serve solo per le API
            name, ctype = STATIC[url.path]
            try:
                data = asset(name)
            except OSError:
                return self._send(
                    500, f"Interfaccia non disponibile: manca il file web/{name}.", "text/plain")
            return self._send(200, data, ctype)
        if url.path not in ("/api/ping", "/api/state", "/api/security"):
            return self._send(404, "non trovato", "text/plain")
        if not self._token_ok():
            return self._json(403, {"error": "token non valido"})
        if url.path == "/api/ping":
            return self._json(200, {"ok": True})
        try:
            if url.path == "/api/state":
                return self._json(200, STATE.get()[0])
            return self._json(200, SECURITY.get(fresh=url.query == "fresh=1"))
        except Exception as e:  # noqa: BLE001 - l'errore va mostrato nell'interfaccia
            return self._json(500, {"error": f"Errore interno: {e}"})

    def _read_body(self):
        """Corpo della richiesta, o None se non è accettabile.

        Va letto anche quando la richiesta è rifiutata: se si chiude la connessione con dati in
        arrivo, il client può perdere la risposta.
        """
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        body = self.rfile.read(max(0, min(length, MAX_DISCARD)))
        return body if 0 <= length <= MAX_BODY else None

    def do_POST(self):
        body = self._read_body()
        if not self._host_ok() or not self._token_ok():
            return self._json(403, {"ok": False, "error": "non autorizzato"})
        path = urlparse(self.path).path
        if path == "/api/shutdown":
            self._json(200, {"ok": True})
            return self._stop()
        if path not in ("/api/action", "/api/settings", "/api/update"):
            return self._json(404, {})
        if body is None:
            return self._json(413, {"ok": False, "error": "richiesta non valida o troppo grande"})
        try:
            data = json.loads(body or b"{}")
            if path == "/api/settings":
                return self._save_settings(data)
            if path == "/api/update":
                return self._update(data)
            result = actions.run(str(data.get("action")), str(data.get("id")))
            return self._json(200, {"ok": True, **result})
        except (actions.Fail, updates.Fail) as e:
            return self._json(200, {"ok": False, "error": str(e)})
        except Exception as e:  # noqa: BLE001
            return self._json(500, {"ok": False, "error": f"Errore interno: {e}"})

    def _stop(self):
        # in un altro thread: shutdown() aspetta la fine di serve_forever()
        threading.Thread(target=self.server.shutdown, daemon=True).start()

    def _update(self, data):
        step = data.get("step") if isinstance(data, dict) else None
        if step == "check":
            return self._json(200, {"ok": True, **updates.check()})
        if step != "install":
            return self._json(400, {"ok": False, "error": "richiesta non valida"})
        updates.install()
        self.server.restart = True
        try:
            self._json(200, {"ok": True, "reopen": updates.how_it_reopens()})
        finally:  # anche se la scheda è stata chiusa durante il download
            self._stop()
        return None

    def _save_settings(self, data):
        if not isinstance(data, dict) or not isinstance(data.get("start_as_admin"), bool):
            return self._json(400, {"ok": False, "error": "impostazione non valida"})
        try:
            privileges.set_start_as_admin(data["start_as_admin"])
        except OSError as e:
            return self._json(200, {"ok": False, "error": f"Impostazione non salvata: {e}"})
        STATE.get(fresh=True)  # la prossima lettura deve già contenere la scelta
        return self._json(200, {"ok": True})


class Server(ThreadingHTTPServer):
    # su Windows SO_REUSEADDR permetterebbe di occupare una porta già in uso; altrove serve a
    # riprendere subito la stessa porta dopo una chiusura
    allow_reuse_address = not IS_WIN
    daemon_threads = True
    restart = False  # True dopo un aggiornamento: allo spegnimento si avvia la nuova versione

    def handle_error(self, request, client_address):
        # scheda chiusa o ricaricata mentre si preparava la risposta: non è un errore
        if not isinstance(sys.exception(), ConnectionError):
            super().handle_error(request, client_address)


def create(first_port, attempts=20):
    for port in range(first_port, first_port + attempts):
        try:
            return Server(("127.0.0.1", port), Handler)
        except OSError:
            continue
    return None

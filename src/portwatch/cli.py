"""Riga di comando."""

import argparse
import json
import sys
import threading
import webbrowser

from . import __version__, console, instance, privileges, server, uninstall, updates
from .state import SECURITY, STATE
from .system import IS_WIN, OWNER, is_elevated, restore_env

DEFAULT_PORT = 7878


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        prog="portwatch",
        description="PortWatch: porte, connessioni e firewall del tuo computer")
    ap.add_argument("--port", type=int,
                    help=f"avvia un'istanza separata su questa porta (default {DEFAULT_PORT})")
    ap.add_argument("--no-open", action="store_true", help="non aprire il browser")
    admin = ap.add_mutually_exclusive_group()
    admin.add_argument("--admin", action="store_true", default=None,
                       help="apri come amministratore, solo per questa volta")
    admin.add_argument("--no-admin", action="store_false", dest="admin",
                       help="apri con i permessi attuali, ignorando l'impostazione salvata")
    # aperto da un PortWatch dell'utente, che resta in attesa
    ap.add_argument("--launched", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--json", action="store_true", help="stampa lo stato in JSON ed esci")
    ap.add_argument("--uninstall", action="store_true",
                    help="disinstalla la copia installata (Linux)")
    ap.add_argument("--version", action="version", version=f"PortWatch {__version__}")
    return ap.parse_args(argv)


def port_option(args):
    return [] if args.port is None else ["--port", str(args.port)]


def restart(args):
    """Dopo un aggiornamento: stessa porta e stessi privilegi; la pagina si riapre sempre."""
    if updates.launched:
        sys.exit(updates.RESTART_CODE)  # riavvia chi ci ha aperto, chiedendo di nuovo la password
    updates.relaunch(["--no-admin", *port_option(args)])


def open_as_admin(args):
    """True se PortWatch è stato aperto come amministratore da un altro processo."""
    wanted = privileges.starts_as_admin() if args.admin is None else args.admin
    if not wanted or is_elevated():
        return False
    extra = ["--no-admin", *port_option(args)]
    if args.no_open:
        extra.append("--no-open")
    outcome = privileges.elevate(extra, lambda url: args.no_open or webbrowser.open(url))
    if outcome == privileges.RESTART:
        updates.relaunch(["--admin", *port_option(args)])
    if outcome:
        return True
    print("Permessi di amministratore non concessi: continuo come utente standard.", flush=True)
    return False


def main(argv=None):
    attached = console.attach()
    args = parse_args(argv)
    restore_env()
    if args.uninstall:
        sys.exit(uninstall.run())
    if args.json:
        report = {"state": STATE.get()[0], "security": SECURITY.get()}
        print(json.dumps(report, default=str, indent=2))
        return
    updates.launched = args.launched and is_elevated() and not IS_WIN and OWNER is not None
    if open_as_admin(args):
        return
    if OWNER:  # il browser non va aperto come root: lo apre chi ha chiesto i permessi
        args.no_open = True
    shared = args.port is None  # con --port si vuole un'istanza a parte
    url = instance.running_url() if shared else None
    if url:
        print(f"PortWatch è già attivo:  {url}", flush=True)
        if not args.no_open:
            webbrowser.open(url)
        return
    srv = server.create(DEFAULT_PORT if shared else args.port)
    if not srv:
        console.fail("Nessuna porta libera trovata.")
    # il token sta nel frammento (#): il browser non lo invia mai nelle richieste
    url = f"http://127.0.0.1:{srv.server_port}{server.HOME_PAGE}#t={server.TOKEN}"
    if shared:
        instance.register(url)
    print(f"PortWatch attivo:  {url}\nPer spegnerlo usa il pulsante rosso nella pagina"
          f"{'' if attached else ' o Ctrl+C'}.", flush=True)
    if attached:
        console.detach()
    try:
        STATE.get()  # primo giro: prepara le misure della CPU
        threading.Thread(target=SECURITY.get, daemon=True).start()
        threading.Thread(target=updates.remove_old, daemon=True).start()
        if not args.no_open:
            threading.Timer(0.4, webbrowser.open, [url]).start()
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        instance.unregister(url)
    if srv.restart:
        restart(args)

"""Istantanee dello stato, con cache per non ripetere le letture più costose."""

import socket
import sys
import threading
import time

from . import __version__, firewall, machine, network, privileges, processes
from .system import is_elevated


class Cache:
    """Valore ricalcolato solo quando è più vecchio di `ttl` secondi."""

    def __init__(self, build, ttl):
        self.build, self.ttl = build, ttl
        self.lock = threading.Lock()
        self.value, self.at = None, 0.0

    def get(self, fresh=False):
        with self.lock:
            if fresh or self.value is None or time.monotonic() - self.at >= self.ttl:
                self.value = self.build()
                self.at = time.monotonic()
            return self.value


def build_state():
    """Processi, porte e connessioni. Ritorna (stato pubblico, bersagli delle azioni)."""
    snap = processes.Snapshot()
    raw, partial = network.raw_sockets(snap)
    ports, connections = network.classify(snap.procs, raw)
    groups, apps, idle, vscode_running, targets = processes.build_services(
        snap, network.tcp_listeners(raw))
    elevated = is_elevated()
    state = {
        "now": time.time(),
        "version": __version__,
        "host": socket.gethostname(),
        "platform": sys.platform,
        "machine": machine.info(),
        "user": privileges.describe(),
        "start_as_admin": privileges.starts_as_admin(),
        "partial": partial or (not elevated and any(p["pid"] is None for p in ports)),
        "vscode_running": vscode_running,
        "groups": groups,
        "apps": apps,
        "idle": idle,
        "ports": ports,
        "connections": connections,
    }
    return state, targets


def build_security():
    """Firewall e interfacce: letture lente, aggiornate di rado."""
    return {
        "now": time.time(),
        "firewall": firewall.collect(),
        "interfaces": network.interfaces(),
    }


STATE = Cache(build_state, ttl=1.5)
SECURITY = Cache(build_security, ttl=60)

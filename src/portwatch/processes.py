"""Fotografia dei processi e raggruppamento dei servizi in progetti e applicazioni."""

import os
import re
import time

import psutil

from . import vscode
from .system import (
    HOME,
    IS_WIN,
    ME,
    ME_USER,
    pretty_cmd,
    restart_allowed,
    same_or_inside,
    short_path,
)

if IS_WIN:
    from . import winproc

SHELLS = {
    "bash", "zsh", "fish", "sh", "dash", "ksh", "tcsh", "csh", "nu", "pwsh", "powershell",
    "cmd", "wsl", "conhost", "openconsole",
}
# processi oltre i quali non si risale nell'albero
BOUNDARY = {
    "launchd", "systemd", "init", "explorer", "sshd", "sshd-session", "login", "screen",
    "zellij", "wezterm-gui", "alacritty", "kitty", "iterm2", "windowsterminal", "services",
    "svchost", "winlogon", "wininit", "userinit", "sihost", "runtimebroker",
}
# processi di sistema o di sessione: mai controllabili da PortWatch
PROTECTED = {
    "system", "registry", "smss", "csrss", "wininit", "winlogon", "services", "lsass",
    "svchost", "dwm", "explorer", "sihost", "fontdrvhost", "systemd", "init", "dbus-daemon",
    "dbus-broker", "gnome-shell", "plasmashell", "xorg", "xwayland", "pipewire",
    "wireplumber", "sshd", "networkmanager",
}
NO_PROJECT = "Senza cartella di progetto"
# cartelle di sistema e di installazione: chi lavora lì non è un tuo progetto
if IS_WIN:
    _LOCAL = os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local")
    APP_DIRS = tuple(filter(None, (
        *map(os.environ.get, ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)",
                              "ProgramW6432", "ProgramData")),
        os.path.join(_LOCAL, "Programs"),
        os.path.join(_LOCAL, "Microsoft"),
    )))
else:
    APP_DIRS = ("/usr", "/opt", "/snap")
_EXTENSION = re.compile(r"[\\/]extensions[\\/][\w-]+\.([\w.-]+?)-\d+\.\d+\.\d+")
ATTRS = ["pid", "ppid", "name", "username", "create_time", "cmdline", "exe"]
SETTLE = 5.0  # secondi: un processo appena nato può non essere ancora leggibile per intero
_known = {}  # {psutil.Process: dati}, solo Windows


def is_interactive_shell(info):
    if vscode.norm_name(info) not in SHELLS:
        return False
    for a in (info.get("cmdline") or [])[1:]:
        if a.lower() in ("-c", "/c", "/k", "-command", "-file", "-encodedcommand"):
            return False
        if not a.startswith(("-", "/")):
            return False  # esegue uno script: è un wrapper, non una shell interattiva
    return True


def is_portwatch(info):
    """Un'istanza di PortWatch, questa o un'altra: eseguibile, script o `python -m portwatch`."""
    n = vscode.norm_name(info)
    if n == "portwatch":
        return True
    if not n.startswith("python"):
        return False
    args = iter((info.get("cmdline") or [])[1:])
    for a in args:
        if a == "-m":
            return next(args, "") == "portwatch"
        if not a.startswith("-"):  # il primo argomento libero è lo script eseguito
            return re.split(r"[\\/]", a)[-1] in ("portwatch", "portwatch.exe")
    return False


def is_console_host(name):
    """La console che Windows affianca ai programmi: non fa parte del servizio."""
    return (name or "").lower() == "conhost.exe"


def is_app_dir(path):
    return bool(path) and any(same_or_inside(path, d) for d in APP_DIRS)


def app_name(info, cwd, internal):
    """Nome di un'applicazione: l'estensione dell'editor, altrimenti il programma."""
    if internal:
        found = _EXTENSION.search(" ".join([cwd or "", *info["cmdline"]]))
        if found:
            return found.group(1)
    name = info.get("name") or "?"
    return name[:-4] if name.lower().endswith(".exe") else name


def read_processes(table):
    """{pid: dati} di tutti i processi visibili.

    Su Windows i dati in `ATTRS` non cambiano finché il processo vive: si leggono una volta sola,
    prendendo padre e ora di avvio da `table`. Su Linux possono cambiare (`exec`, cambio di
    utente o di padre) e la lettura costa poco: si ripete ogni volta.
    """
    global _known
    procs, known, now = {}, {}, time.time()
    for p in psutil.process_iter():
        # scarta chi è terminato e i PID riciclati, che porterebbero i dati del processo precedente
        if not p.is_running():
            continue
        data, entry = _known.get(p), table.get(p.pid)
        try:
            if data and entry and data["create_time"] != entry.created:
                data, p = None, psutil.Process(p.pid)  # PID riciclato di un processo protetto
            if data is None:
                data = _read(p, entry)
        except psutil.NoSuchProcess:
            continue
        if IS_WIN and now - (data["create_time"] or 0) > SETTLE:
            known[p] = data
        procs[p.pid] = {**data, "_p": p}
    _known = known
    return procs


def _read(p, entry):
    if entry is None:
        data = p.as_dict(ATTRS)
    else:
        data = p.as_dict([a for a in ATTRS if a not in ("ppid", "create_time")])
        data.update(ppid=entry.ppid, create_time=entry.created)
    data["cmdline"] = data["cmdline"] or []
    return data


class Snapshot:
    """Tutti i processi visibili in un istante, con la gerarchia padre/figlio verificata."""

    def __init__(self, procs=None):
        # tabella di sistema (solo Windows): serve anche a sapere chi è sospeso
        self._table = winproc.process_table() if IS_WIN and procs is None else {}
        self.procs = read_processes(self._table) if procs is None else procs
        self.children = {}
        for pid in self.procs:
            parent = self.parent(pid)
            if parent is not None:
                self.children.setdefault(parent, []).append(pid)
        self._cwd = {}
        self._via_vscode = {}
        # PortWatch e tutti i suoi antenati (uv, portwatch.exe, ...)
        self.own_lineage, cur = set(), ME.pid
        while cur is not None and cur not in self.own_lineage:
            self.own_lineage.add(cur)
            cur = self.parent(cur)

    def parent(self, pid):
        """PID del padre, ignorando i PID riciclati (frequenti su Windows)."""
        info = self.procs.get(pid)
        if not info:
            return None
        ppid = info.get("ppid")
        par = self.procs.get(ppid)
        if not par or ppid == pid:
            return None
        born, par_born = info.get("create_time"), par.get("create_time")
        if born and par_born and par_born > born + 1:
            return None
        return ppid

    def mine(self, pid):
        info = self.procs.get(pid)
        return bool(info) and info.get("username") == ME_USER

    def cwd(self, pid):
        if pid not in self._cwd:
            try:
                self._cwd[pid] = os.path.normpath(self.procs[pid]["_p"].cwd())
            except (psutil.Error, OSError, KeyError):
                self._cwd[pid] = None
        return self._cwd[pid]

    def stopped(self, pid):
        """True se il processo è sospeso. Non va in cache: cambia con pausa e ripresa."""
        if pid in self._table:
            return self._table[pid].suspended
        try:
            return self.procs[pid]["_p"].status() == psutil.STATUS_STOPPED
        except (psutil.Error, OSError):
            return False

    def via_vscode(self, pid):
        chain, cur, result = [], pid, False
        while cur is not None and cur not in chain and len(chain) < 64:
            if cur in self._via_vscode:
                result = self._via_vscode[cur]
                break
            chain.append(cur)
            if vscode.is_internal(self.procs.get(cur, {})):
                result = True
                break
            cur = self.parent(cur)
        for c in chain:
            self._via_vscode[c] = result
        return result

    def is_boundary(self, pid):
        info = self.procs[pid]
        n = vscode.norm_name(info)
        return (
            pid <= 4
            or pid in self.own_lineage  # un servizio riavviato è figlio di PortWatch
            or is_portwatch(info)
            or not self.mine(pid)
            or vscode.is_internal(info)
            or is_interactive_shell(info)
            or n in BOUNDARY
            or "terminal" in n
            or n.startswith("tmux")
        )

    def service_root(self, pid):
        """Risale ai wrapper (npm, uv, ...) che condividono la cartella di lavoro."""
        cur, seen = pid, {pid}
        while True:
            par = self.parent(cur)
            if par is None or par in seen or self.is_boundary(par):
                return cur
            c1, c2 = self.cwd(cur), self.cwd(par)
            if not c1 or c1 != c2 or c1 == HOME or os.path.dirname(c1) == c1:
                return cur
            cur = par
            seen.add(cur)

    def tree(self, root):
        order, seen, stack = [], set(), [(root, 0)]
        while stack:
            pid, depth = stack.pop()
            if pid in seen:
                continue
            seen.add(pid)
            order.append((pid, depth))
            stack.extend(
                (c, depth + 1)
                for c in sorted(self.children.get(pid, []), reverse=True)
                # una console con figli resta: nasconderla nasconderebbe anche loro
                if c in self.children or not is_console_host(self.procs[c].get("name"))
            )
        return order


def build_services(snap, listeners):
    """Raggruppa i servizi TCP dell'utente.

    `listeners` è {pid: {porta: {indirizzi}}}. Ritorna (progetti, applicazioni,
    cartelle_inattive, vscode_attivo, bersagli_delle_azioni).
    """
    vscode_running = any(snap.mine(p) and vscode.is_app(i) for p, i in snap.procs.items())
    folders = vscode.open_folders() if vscode_running else set()

    sessions = set()  # cartelle con un terminale dell'editor aperto
    for pid, info in snap.procs.items():
        if (snap.mine(pid) and is_interactive_shell(info) and snap.via_vscode(pid)
                and not vscode.is_app(info)):
            root = vscode.project_root(snap.cwd(pid), folders)
            if root:
                sessions.add(root)

    by_root = {}
    for pid in listeners:
        if pid != ME.pid and snap.mine(pid) and not is_portwatch(snap.procs[pid]):
            by_root.setdefault(snap.service_root(pid), []).append(pid)

    projects, apps, targets = {}, {}, {}
    for root, lpids in by_root.items():
        order = snap.tree(root)
        if any(pid == ME.pid for pid, _ in order):
            continue
        service, target = _describe(snap, root, order, listeners)
        cwd = snap.cwd(min(lpids)) or snap.cwd(root)
        service["cwd"] = short_path(cwd)
        targets[service["id"]] = target
        if service["internal"] or is_app_dir(cwd):
            groups, folder = apps, cwd
            name = key = app_name(snap.procs[root], cwd, service["internal"])
        else:
            groups, folder = projects, vscode.project_root(cwd, folders)
            key = folder or ""
            name = (os.path.basename(folder) or folder) if folder else NO_PROJECT
        group = groups.setdefault(key, {
            "folder": short_path(folder),
            "name": name,
            "services": [],
            "via_vscode": False,
            "open_in_vscode": groups is projects and (folder in folders or folder in sessions),
        })
        group["services"].append(service)
        group["via_vscode"] |= service["via_vscode"] and not service["internal"]

    projects, apps = _sorted(projects), _sorted(apps)
    shown = {g["folder"] for g in projects}
    idle = sorted({short_path(f) for f in folders | sessions} - shown)
    return projects, apps, idle, vscode_running, targets


def _sorted(groups):
    out = list(groups.values())
    for g in out:
        g["services"].sort(key=lambda s: s["ports"][0]["port"] if s["ports"] else 0)
    out.sort(key=lambda g: (not g["via_vscode"], g["name"] == NO_PROJECT, g["name"].lower()))
    return out


def _describe(snap, root, order, listeners):
    info = snap.procs[root]
    ports = {}
    for pid, _ in order:
        for port, addrs in listeners.get(pid, {}).items():
            ports.setdefault(port, {"port": port, "addrs": set(), "pid": pid})["addrs"] |= addrs
    port_list = [{**ports[n], "addrs": sorted(ports[n]["addrs"])} for n in sorted(ports)]

    cpu, rss = 0.0, 0
    for pid, _ in order:
        try:
            cpu += snap.procs[pid]["_p"].cpu_percent(None)
            rss += snap.procs[pid]["_p"].memory_info().rss
        except (psutil.Error, OSError):
            pass
    stopped = sum(snap.stopped(pid) for pid, _ in order)
    status = "paused" if stopped == len(order) else "mixed" if stopped else "running"

    internal = vscode.is_internal(info)
    protected = any(vscode.norm_name(snap.procs[pid]) in PROTECTED for pid, _ in order)
    readonly = "Processo interno dell'editor" if internal else (
        "Processo di sistema" if protected else "")
    created = info.get("create_time") or 0
    sid = f"{root}:{created:.2f}"
    service = {
        "id": sid,
        "pid": root,
        "title": pretty_cmd(info["cmdline"], info.get("name")),
        "started": created,
        "ports": port_list,
        "status": status,
        "cpu": round(cpu, 1),
        "rss": rss,
        "via_vscode": snap.via_vscode(root),
        "internal": internal,
        "readonly": readonly,
        "can_restart": bool(info["cmdline"]) and not readonly and restart_allowed(),
        "procs": [
            {
                "pid": pid,
                "depth": depth,
                "name": snap.procs[pid].get("name") or "?",
                "cmd": pretty_cmd(snap.procs[pid]["cmdline"], snap.procs[pid].get("name"), 110),
                "ports": sorted(listeners.get(pid, {})),
            }
            for pid, depth in order
        ],
    }
    target = {
        "proc": info["_p"],
        "readonly": readonly,
        "ports": [p["port"] for p in port_list],
    }
    return service, target

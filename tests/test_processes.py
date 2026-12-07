import os
from types import SimpleNamespace

import psutil
import pytest

from portwatch import processes
from portwatch.system import IS_WIN, ME_USER


class FakeProc:
    def __init__(self, cwd, status=psutil.STATUS_RUNNING):
        self._cwd, self._status = cwd, status

    def cwd(self):
        return self._cwd

    def status(self):
        return self._status

    def cpu_percent(self, _):
        return 1.0

    def memory_info(self):
        return SimpleNamespace(rss=1000)


def info(name, ppid, cwd, cmdline=None, user=ME_USER, created=100.0, **kw):
    return {"name": name, "ppid": ppid, "username": user, "create_time": created,
            "cmdline": cmdline or [name, "server.js"], "exe": "", "_p": FakeProc(cwd, **kw)}


@pytest.mark.parametrize(("name", "cmdline", "expected"), [
    ("portwatch.exe", [], True),
    ("python.exe", ["python", "-m", "portwatch"], True),
    ("python3", ["python3", "-u", "/x/.venv/bin/portwatch"], True),
    ("python", ["python", "server.py", "-m", "portwatch"], False),
    ("node", ["node", "portwatch"], False),
])
def test_is_portwatch(name, cmdline, expected):
    assert processes.is_portwatch({"name": name, "cmdline": cmdline}) is expected


@pytest.mark.parametrize(("cmdline", "expected"), [
    (["bash"], True),
    (["bash", "-l"], True),
    (["bash", "-c", "npm start"], False),
    (["bash", "script.sh"], False),
])
def test_is_interactive_shell(cmdline, expected):
    assert processes.is_interactive_shell({"name": "bash", "cmdline": cmdline}) is expected


def test_app_name():
    ext = {"name": "node.exe", "cmdline": ["/h/.vscode/extensions/ms-python.vscode-pylance-2026.4.1/s.js"]}
    assert processes.app_name(ext, None, True) == "vscode-pylance"
    assert processes.app_name({"name": "ollama.exe", "cmdline": []}, None, False) == "ollama"


def test_recycled_parent_pid_is_ignored(tmp_path):
    snap = processes.Snapshot({
        10: info("npm", 0, str(tmp_path), created=500.0),
        11: info("node", 10, str(tmp_path), created=100.0),  # più vecchio del "padre"
    })
    assert snap.parent(11) is None


@pytest.mark.parametrize("allowed", [True, False])  # False: amministratore su Windows
def test_wrapper_and_child_form_one_project_service(tmp_path, monkeypatch, allowed):
    monkeypatch.setattr(processes, "restart_allowed", lambda: allowed)
    (tmp_path / "package.json").touch()
    cwd = str(tmp_path)
    snap = processes.Snapshot({
        10: info("bash", 0, cwd, ["bash"]),  # shell interattiva: confine
        11: info("npm", 10, cwd),
        12: info("node", 11, cwd),
    })
    projects, apps, _, _, targets = processes.build_services(snap, {12: {3000: {"127.0.0.1"}}})
    assert apps == []
    [group] = projects
    assert group["name"] == tmp_path.name
    [service] = group["services"]
    assert service["pid"] == 11
    assert [p["pid"] for p in service["procs"]] == [11, 12]
    assert service["status"] == "running"
    assert service["can_restart"] is allowed
    assert targets[service["id"]]["ports"] == [3000]


def test_paused_and_protected_services(tmp_path):
    snap = processes.Snapshot({
        20: info("svchost.exe", 0, str(tmp_path), status=psutil.STATUS_STOPPED)})
    projects, _, _, _, _ = processes.build_services(snap, {20: {135: {"0.0.0.0"}}})
    [service] = projects[0]["services"]
    assert service["status"] == "paused"
    assert service["readonly"]
    assert not service["can_restart"]


def test_installation_folders_are_applications():
    folder = os.path.join(processes.APP_DIRS[0], "prodotto")
    snap = processes.Snapshot({30: info("ollama", 0, folder)})
    projects, apps, _, _, _ = processes.build_services(snap, {30: {11434: {"127.0.0.1"}}})
    assert projects == []
    assert apps[0]["name"] == "ollama"


def test_other_users_and_portwatch_are_hidden(tmp_path):
    cwd = str(tmp_path)
    snap = processes.Snapshot({
        40: info("node", 0, cwd, user="altro"),
        41: info("portwatch", 0, cwd),
    })
    projects, apps, _, _, targets = processes.build_services(
        snap, {40: {1: {"::"}}, 41: {2: {"::"}}})
    assert (projects, apps, targets) == ([], [], {})


@pytest.mark.skipif(not IS_WIN, reason="solo Windows")
def test_windows_process_table():
    from portwatch import winproc

    me = psutil.Process()
    entry = winproc.process_table()[me.pid]
    assert entry.ppid == me.ppid()
    assert entry.created == pytest.approx(me.create_time(), abs=0.01)
    assert not entry.suspended

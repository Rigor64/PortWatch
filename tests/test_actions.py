"""Azioni provate su un processo vero, avviato e chiuso dal test."""

import socket
import subprocess
import sys
import time

import psutil
import pytest

from portwatch import actions
from portwatch.state import STATE
from portwatch.system import IS_WIN

SERVER = """
import socket, sys, time
s = socket.socket()
s.bind(("127.0.0.1", int(sys.argv[1])))
s.listen()
time.sleep(120)
"""


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def find_service(port, timeout=15.0):
    """Il servizio in ascolto su `port`, appena compare nello stato."""
    end = time.time() + timeout
    while time.time() < end:
        state, _ = STATE.get(fresh=True)
        for group in state["groups"] + state["apps"]:
            for service in group["services"]:
                if any(p["port"] == port for p in service["ports"]):
                    return service
        time.sleep(0.2)
    pytest.fail(f"nessun servizio sulla porta {port}")


def kill_tree(pid):
    try:
        root = psutil.Process(pid)
        tree = [root, *root.children(recursive=True)]
    except psutil.NoSuchProcess:
        return
    actions.terminate_tree(tree)


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(actions, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(actions, "restart_allowed", lambda: True)  # anche su Windows elevato
    (tmp_path / "server.py").write_text(SERVER, encoding="utf-8")
    port = free_port()
    child = subprocess.Popen([sys.executable, "server.py", str(port)], cwd=tmp_path)
    pids = [child.pid]
    try:
        found = find_service(port)
        pids.append(found["pid"])
        yield port, found, pids
    finally:
        for pid in pids:
            kill_tree(pid)
        child.wait(timeout=10)


def test_pause_resume_restart_kill(service):
    port, found, pids = service
    actions.run("pause", found["id"])
    assert find_service(port)["status"] == "paused"
    actions.run("resume", found["id"])
    assert find_service(port)["status"] == "running"

    actions.run("restart", found["id"])
    restarted = find_service(port)
    pids.append(restarted["pid"])
    assert restarted["id"] != found["id"]

    actions.run("kill", restarted["id"])
    state, targets = STATE.get(fresh=True)
    assert restarted["id"] not in targets
    assert not any(p["port"] == port and p["proto"] == "TCP" for p in state["ports"])


# un genitore che non raccoglie il figlio terminato
LAZY_PARENT = """
import subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
print(child.pid, flush=True)
time.sleep(120)
"""


@pytest.mark.skipif(IS_WIN, reason="su Windows non esistono processi zombie")
def test_zombie_counts_as_terminated():
    parent = subprocess.Popen([sys.executable, "-c", LAZY_PARENT], stdout=subprocess.PIPE, text=True)
    try:
        child = psutil.Process(int(parent.stdout.readline()))
        assert actions.terminate_tree([child], timeout=1.0) == []
    finally:
        parent.kill()
        parent.wait()


def test_unknown_action_and_service():
    with pytest.raises(actions.Fail, match="sconosciuta"):
        actions.run("format", "1:0")
    with pytest.raises(actions.Fail, match="non esiste"):
        actions.run("kill", "999999999:0.00")


def test_readonly_service_is_refused(monkeypatch):
    target = {"readonly": "Processo di sistema", "proc": None, "ports": []}
    monkeypatch.setattr(actions.STATE, "get", lambda fresh=False: ({}, {"x": target}))
    with pytest.raises(actions.Fail, match="sola lettura"):
        actions.run("kill", "x")


def test_restart_never_raises_privileges(monkeypatch):
    monkeypatch.setattr(actions, "restart_allowed", lambda: False)
    with pytest.raises(actions.Fail, match="amministratore"):
        actions._restart(None, [], [])


def test_tree_containing_portwatch_is_refused():
    with pytest.raises(actions.Fail, match="PortWatch"):
        actions._check_allowed([psutil.Process()])


def test_find_program(tmp_path):
    assert actions.find_program(sys.executable, str(tmp_path), "")
    assert actions.find_program("./manca", str(tmp_path), "") is None
    assert actions.find_program("programma-inesistente", str(tmp_path), str(tmp_path)) is None

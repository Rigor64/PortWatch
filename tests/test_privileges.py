import os
import stat
import sys

import pytest

from portwatch import cli, privileges, system
from portwatch.system import IS_WIN

unix = pytest.mark.skipif(IS_WIN, reason="solo Linux")


@pytest.fixture(autouse=True)
def private_flag(tmp_path, monkeypatch):
    monkeypatch.setattr(privileges, "FLAG", tmp_path / "dati" / "admin")


def test_preference_is_saved_and_removed():
    assert not privileges.starts_as_admin()
    privileges.set_start_as_admin(True)
    assert privileges.starts_as_admin()
    privileges.set_start_as_admin(False)
    privileges.set_start_as_admin(False)
    assert not privileges.starts_as_admin()


@pytest.mark.parametrize(("win", "elevated", "role"), [
    (True, True, "amministratore"), (False, True, "root"),
    (True, False, "utente standard"), (False, False, "utente standard"),
])
def test_describe(monkeypatch, win, elevated, role):
    monkeypatch.setattr(privileges, "IS_WIN", win)
    monkeypatch.setattr(privileges, "is_elevated", lambda: elevated)
    monkeypatch.setattr(privileges, "ME_USER", "PC\\mario")
    assert privileges.describe() == {"name": "mario", "role": role, "elevated": elevated}


@unix
@pytest.mark.parametrize(("euid", "env", "found"), [
    (0, {"SUDO_UID": "me"}, True),
    (0, {"PKEXEC_UID": "me"}, True),
    (0, {}, False),
    (0, {"SUDO_UID": "0"}, False),
    (0, {"SUDO_UID": "boh"}, False),
    (1000, {"SUDO_UID": "me"}, False),  # senza root la variabile non conta
])
def test_invoking_user(monkeypatch, euid, env, found):
    import pwd

    someone = next(u for u in pwd.getpwall() if u.pw_uid)
    monkeypatch.setattr(system.os, "geteuid", lambda: euid)
    for name in ("SUDO_UID", "PKEXEC_UID"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, str(someone.pw_uid) if value == "me" else value)
    user = system.invoking_user()
    assert (user and user.pw_uid) == (someone.pw_uid if found else None)


def fake_tool(tmp_path, monkeypatch, script):
    tool = tmp_path / "pkexec"
    tool.write_text(f"#!/bin/sh\n{script}\n")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(privileges, "_elevation_tool", lambda: str(tool))


@unix
def test_browser_is_opened_by_the_user_process(tmp_path, monkeypatch):
    log = tmp_path / "argomenti"
    fake_tool(tmp_path, monkeypatch,
              f'echo "$@" > "{log}"; echo "PortWatch attivo:  http://127.0.0.1:7878/dashboard#t=a-b_c"')
    opened = []
    assert privileges.elevate(["--port", "9000"], opened.append)
    assert opened == ["http://127.0.0.1:7878/dashboard#t=a-b_c"]
    assert log.read_text().split() == [
        sys.executable, "-B", "-m", "portwatch", "--port", "9000", "--no-open", "--launched"]


@unix
def test_restart_is_requested_after_an_update(tmp_path, monkeypatch):
    fake_tool(tmp_path, monkeypatch, "echo http://127.0.0.1:7878/dashboard; exit 75")
    assert privileges.elevate([], lambda url: None) == privileges.RESTART
    relaunched = []
    monkeypatch.setattr(cli, "is_elevated", lambda: False)
    monkeypatch.setattr(cli.updates, "relaunch", relaunched.append)
    assert cli.open_as_admin(cli.parse_args(["--admin", "--port", "9000", "--no-open"]))
    assert relaunched == [["--admin", "--port", "9000"]]


@unix
def test_refused_password_is_reported(tmp_path, monkeypatch):
    fake_tool(tmp_path, monkeypatch, "exit 126")
    assert not privileges.elevate([], pytest.fail)
    monkeypatch.setattr(privileges, "_elevation_tool", lambda: None)
    assert not privileges.elevate([], pytest.fail)


@pytest.mark.parametrize(("argv", "saved", "elevated", "asks"), [
    ([], False, False, False),
    ([], True, False, True),
    ([], True, True, False),
    (["--admin"], False, False, True),
    (["--no-admin"], True, False, False),
])
def test_when_permissions_are_requested(monkeypatch, argv, saved, elevated, asks):
    calls = []
    privileges.set_start_as_admin(saved)
    monkeypatch.setattr(cli, "is_elevated", lambda: elevated)
    monkeypatch.setattr(privileges, "elevate", lambda args, on_url: calls.append(args) or True)
    assert cli.open_as_admin(cli.parse_args(argv)) is asks
    assert calls == ([["--no-admin"]] if asks else [])


def test_refusal_continues_as_standard_user(monkeypatch, capsys):
    monkeypatch.setattr(cli, "is_elevated", lambda: False)
    monkeypatch.setattr(privileges, "elevate", lambda args, on_url: False)
    assert not cli.open_as_admin(cli.parse_args(["--admin"]))
    assert "utente standard" in capsys.readouterr().out


@pytest.mark.skipif(IS_WIN or os.geteuid() != 0 or not system.OWNER, reason="solo con sudo")
def test_root_writes_the_preference_as_the_user(tmp_path, monkeypatch):
    os.chown(tmp_path, system.OWNER.pw_uid, system.OWNER.pw_gid)
    for parent in list(tmp_path.parents)[:2]:
        parent.chmod(0o755)
    monkeypatch.setattr(privileges, "FLAG", tmp_path / "dati" / "admin")
    privileges.set_start_as_admin(True)
    assert privileges.FLAG.stat().st_uid == system.OWNER.pw_uid

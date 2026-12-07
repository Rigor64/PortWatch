import sys
import threading

import pytest

from portwatch import instance, server, uninstall, updates


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """Una finta installazione in tmp_path, con i file che crea install.sh."""
    monkeypatch.setattr(uninstall, "HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    monkeypatch.setattr(uninstall, "IS_LINUX", True)
    monkeypatch.setattr(uninstall, "is_elevated", lambda: False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(instance, "FILE", tmp_path / "instance")
    monkeypatch.setattr(instance, "is_elevated", lambda: False)
    files = [tmp_path / ".local/bin/portwatch", tmp_path / "share/applications/portwatch.desktop",
             tmp_path / "share/icons/hicolor/48x48/apps/portwatch.png"]
    for file in [*files, tmp_path / ".portwatch/admin"]:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
    monkeypatch.setattr(updates, "executable", files[0].resolve)
    return files


def test_removes_installed_files_and_keeps_settings(installed, tmp_path, monkeypatch):
    monkeypatch.setattr(uninstall, "_confirm", lambda: True)
    monkeypatch.setattr(uninstall, "_tell", lambda text: None)
    assert uninstall.run() == 0
    assert not any(file.exists() for file in installed)
    assert (tmp_path / ".portwatch/admin").exists()


def test_nothing_is_removed_without_confirmation(installed, monkeypatch):
    monkeypatch.setattr(uninstall, "_terminal", lambda: False)
    monkeypatch.setattr(uninstall.shutil, "which", lambda name: None)  # nessuna finestra
    assert uninstall.run() == 1
    assert all(file.exists() for file in installed)


@pytest.mark.parametrize("case", ["windows", "root", "source", "other copy"])
def test_only_the_installed_copy_can_be_removed(installed, tmp_path, monkeypatch, case):
    if case == "windows":
        monkeypatch.setattr(uninstall, "IS_LINUX", False)
    elif case == "root":
        monkeypatch.setattr(uninstall, "is_elevated", lambda: True)
    elif case == "source":
        monkeypatch.setattr(sys, "frozen", False)
    else:
        monkeypatch.setattr(updates, "executable", lambda: tmp_path / "altrove" / "portwatch")
    monkeypatch.setattr(uninstall, "_tell", lambda text: None)
    monkeypatch.setattr(uninstall, "_confirm", lambda: pytest.fail("non deve chiedere"))
    assert uninstall.run() == 1
    assert all(file.exists() for file in installed)


def test_running_instance_is_stopped(installed):
    srv = server.create(0, attempts=1)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        instance.register(f"http://127.0.0.1:{srv.server_port}{server.HOME_PAGE}#t={server.TOKEN}")
        uninstall.stop_running()
        thread.join(5)
        assert not thread.is_alive()
    finally:
        srv.shutdown()
        srv.server_close()

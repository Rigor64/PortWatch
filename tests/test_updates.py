import hashlib
import io
import json
import os
import tarfile

import pytest

from portwatch import updates
from portwatch.system import IS_WIN

unix = pytest.mark.skipif(IS_WIN, reason="solo Linux")
GOOD = b"#!/bin/sh\nexit 0\n"


def archive(program):
    if IS_WIN:
        return program
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        member = tarfile.TarInfo(updates.asset_name().removesuffix(".tar.gz") + "/portwatch")
        member.size = len(program)
        tar.addfile(member, io.BytesIO(program))
    return out.getvalue()


@pytest.fixture
def publish(tmp_path, monkeypatch):
    """Finta release; ritorna la funzione che la pubblica e l'eseguibile installato."""
    target = tmp_path / "portwatch"
    target.write_bytes(b"vecchio")
    monkeypatch.setattr(updates, "executable", lambda: target)
    monkeypatch.setattr(updates, "blocked", lambda: "")
    monkeypatch.setattr(updates, "__version__", "0.9.0")

    def run(tag="v0.10.0", program=GOOD, **changes):
        data = archive(program)
        asset = {"name": updates.asset_name(), "browser_download_url": updates.DOWNLOADS + "x",
                 "digest": "sha256:" + hashlib.sha256(data).hexdigest(), **changes}
        release = json.dumps({"tag_name": tag, "assets": [asset]}).encode()
        monkeypatch.setattr(updates, "_fetch", lambda url, limit: release if url == updates.API else data)
        return target

    return run


@pytest.mark.parametrize(("tag", "available"), [
    ("v0.10.0", True), ("0.9.1", True), ("v0.9.0", False), ("v0.8.9", False)])
def test_check_compares_numbers(publish, tag, available):
    publish(tag)
    assert updates.check() == {"latest": tag.removeprefix("v"), "available": available, "blocked": ""}


def test_missing_file_for_this_system(publish):
    publish(name="altro")
    assert updates.check()["blocked"]
    with pytest.raises(updates.Fail, match="non è disponibile"):
        updates.install()


@unix
def test_install_replaces_the_executable(publish):
    target = publish()
    updates.install()
    assert target.read_bytes() == GOOD
    assert os.access(target, os.X_OK)
    assert list(target.parent.iterdir()) == [target]


@pytest.mark.parametrize(("changes", "message"), [
    ({"digest": "sha256:00"}, "danneggiato"),
    ({"digest": None}, "non verificabile"),
    ({"browser_download_url": "https://evil.example/x"}, "non verificabile"),
    ({"tag": "v0.9.0"}, "già aggiornato"),
    ({"tag": "boh"}, "non riconosciuta"),
])
def test_bad_release_keeps_the_current_version(publish, changes, message):
    target = publish(**changes)
    with pytest.raises(updates.Fail, match=message):
        updates.install()
    assert target.read_bytes() == b"vecchio"


@unix
def test_version_that_does_not_start_is_discarded(publish):
    target = publish(program=b"#!/bin/sh\nexit 1\n")
    with pytest.raises(updates.Fail, match="non si avvia"):
        updates.install()
    assert target.read_bytes() == b"vecchio"
    assert list(target.parent.iterdir()) == [target]


def test_windows_swap_keeps_the_running_file(tmp_path, monkeypatch):
    target = tmp_path / "portwatch.exe"
    target.write_bytes(b"vecchio")
    monkeypatch.setattr(updates.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 0}))
    updates._replace_windows(b"nuovo", target)
    assert target.read_bytes() == b"nuovo"
    assert updates._old(target).read_bytes() == b"vecchio"
    assert len(list(tmp_path.iterdir())) == 2


def test_source_checkout_is_not_updated():
    assert "git" in updates.blocked()


@unix
def test_root_does_not_rerun_a_user_file(tmp_path, monkeypatch):
    monkeypatch.setattr(updates.sys, "frozen", True, raising=False)
    monkeypatch.setattr(updates, "executable", lambda: tmp_path / "portwatch")
    monkeypatch.setattr(updates, "is_elevated", lambda: True)
    monkeypatch.setattr(updates, "_root_folder", lambda folder: False)
    assert "sudo" in updates.blocked()
    monkeypatch.setattr(updates, "_root_folder", lambda folder: True)
    assert updates.blocked() == ""

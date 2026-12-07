import threading

import pytest

from portwatch import instance, server
from portwatch.system import IS_WIN


@pytest.fixture(autouse=True)
def private_file(tmp_path, monkeypatch):
    monkeypatch.setattr(instance, "DATA_DIR", tmp_path)
    monkeypatch.setattr(instance, "FILE", tmp_path / "instance")
    monkeypatch.setattr(instance, "is_elevated", lambda: False)


@pytest.fixture
def url():
    srv = server.create(0, attempts=1)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}{server.HOME_PAGE}#t={server.TOKEN}"
    srv.shutdown()
    srv.server_close()


def test_running_instance_is_found(url):
    assert instance.running_url() is None
    instance.register(url)
    assert instance.running_url() == url
    instance.unregister(url)
    assert instance.running_url() is None


def test_wrong_token_is_not_our_instance(url):
    instance.register(url + "x")
    assert instance.running_url() is None


@pytest.mark.parametrize("text", ["", "boh", "http://evil.example:80/#t=x", "http://127.0.0.1:x/",
                                  "http://127.0.0.1:1/dashboard#t=x"])
def test_bad_or_stale_file_is_ignored(text):
    instance.FILE.write_text(text)
    assert instance.running_url() is None


def test_other_instance_is_not_unregistered(url):
    instance.register(url)
    instance.unregister("http://127.0.0.1:1/dashboard#t=altro")
    assert instance.running_url() == url


@pytest.mark.parametrize("linux", [True, False])
def test_elevated_instance_is_never_shared_with_the_user(url, tmp_path, monkeypatch, linux):
    root_file = tmp_path / "run" / "instance-1000"
    monkeypatch.setattr(instance, "is_elevated", lambda: True)
    monkeypatch.setattr(instance, "IS_LINUX", linux)
    monkeypatch.setattr(instance, "ROOT_FILE", root_file)
    instance.register(url)
    assert not instance.FILE.exists()
    assert root_file.exists() is linux
    assert instance.running_url() == (url if linux else None)
    instance.unregister(url)
    assert not root_file.exists()


@pytest.mark.skipif(IS_WIN, reason="permessi Unix")
def test_file_is_private(url):
    instance.register(url)
    assert instance.FILE.stat().st_mode & 0o777 == 0o600

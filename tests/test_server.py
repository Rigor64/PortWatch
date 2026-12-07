import http.client
import json
import threading

import pytest

from portwatch import server, state


@pytest.fixture(scope="module")
def srv():
    s = server.create(0, attempts=1)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def request(srv, path, method="GET", token=True, headers=None, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=10)
    sent = {"X-Token": server.TOKEN} if token else {}
    conn.request(method, path, body=body, headers={**sent, **(headers or {})})
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response, data


def test_root_redirects_to_dashboard(srv):
    response, _ = request(srv, "/")
    assert response.status == 302
    assert response.headers["Location"] == "/dashboard"


@pytest.mark.parametrize("path", list(server.STATIC))
def test_static_files_exist(srv, path):
    response, data = request(srv, path, token=False)
    assert response.status == 200
    assert data
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_missing_interface_file_is_explained(srv, monkeypatch):
    def missing(name):
        raise FileNotFoundError(name)

    monkeypatch.setattr(server, "asset", missing)
    response, data = request(srv, "/dashboard")
    assert response.status == 500
    assert "index.html" in data.decode()


def test_api_requires_token(srv):
    assert request(srv, "/api/state", token=False)[0].status == 403
    assert request(srv, "/api/action", "POST", token=False, body="{}")[0].status == 403


def test_foreign_host_is_refused(srv):
    assert request(srv, "/dashboard", headers={"Host": "evil.example"})[0].status == 403


def test_unknown_path(srv):
    assert request(srv, "/../server.py")[0].status == 404


def test_state_is_returned(srv, monkeypatch):
    monkeypatch.setattr(state.STATE, "get", lambda fresh=False: ({"host": "prova"}, {}))
    response, data = request(srv, "/api/state")
    assert response.status == 200
    assert json.loads(data) == {"host": "prova"}


def test_action_errors(srv):
    response, data = request(srv, "/api/action", "POST", body='{"action": "format"}')
    assert response.status == 200
    assert json.loads(data)["ok"] is False
    big = "x" * (server.MAX_BODY + 1)
    assert request(srv, "/api/action", "POST", body=big)[0].status == 413


def test_cache_respects_ttl():
    calls = []
    cache = state.Cache(lambda: calls.append(1) or len(calls), ttl=60)
    assert (cache.get(), cache.get(), cache.get(fresh=True)) == (1, 1, 2)


def test_port_is_reused_right_after_closing():
    first = server.create(0, attempts=1)
    port = first.server_port
    threading.Thread(target=first.serve_forever, daemon=True).start()
    request(first, "/dashboard")  # il server chiude per primo: la connessione resta in TIME_WAIT
    first.shutdown()
    first.server_close()
    second = server.create(port, attempts=1)
    assert second
    second.server_close()


def test_shutdown_requires_token_and_stops_the_server():
    srv = server.create(0, attempts=1)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    assert request(srv, "/api/shutdown", "POST", token=False, body="{}")[0].status == 403
    assert request(srv, "/api/shutdown")[0].status == 404  # una GET non spegne nulla
    assert thread.is_alive()
    assert request(srv, "/api/shutdown", "POST", body="{}")[0].status == 200
    thread.join(5)
    assert not thread.is_alive()
    srv.server_close()


def test_settings(srv, monkeypatch):
    saved = []
    monkeypatch.setattr(server.privileges, "set_start_as_admin", saved.append)
    monkeypatch.setattr(state.STATE, "get", lambda fresh=False: ({}, {}))
    ok = '{"start_as_admin": true}'
    assert request(srv, "/api/settings", "POST", token=False, body=ok)[0].status == 403
    assert request(srv, "/api/settings", "POST", body='{"start_as_admin": "si"}')[0].status == 400
    assert request(srv, "/api/settings", "POST", body="[]")[0].status == 400
    assert saved == []
    assert json.loads(request(srv, "/api/settings", "POST", body=ok)[1]) == {"ok": True}
    assert saved == [True]


def test_update_stops_the_server_for_the_restart(monkeypatch):
    def broken():
        raise server.updates.Fail("rete assente")

    srv = server.create(0, attempts=1)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    install = '{"step": "install"}'
    assert request(srv, "/api/update", "POST", token=False, body=install)[0].status == 403
    assert request(srv, "/api/update", "POST", body="{}")[0].status == 400
    monkeypatch.setattr(server.updates, "install", broken)
    assert json.loads(request(srv, "/api/update", "POST", body=install)[1])["error"] == "rete assente"
    assert thread.is_alive()
    assert not srv.restart
    monkeypatch.setattr(server.updates, "install", lambda: None)
    assert json.loads(request(srv, "/api/update", "POST", body=install)[1])["ok"]
    thread.join(5)
    assert not thread.is_alive()
    assert srv.restart
    srv.server_close()

import os

import pytest

from portwatch import system
from portwatch.system import (
    pretty_cmd,
    redact_args,
    redact_url,
    same_or_inside,
    short_path,
)


def test_short_path_abbreviates_home():
    assert short_path(system.HOME) == "~"
    assert short_path(os.path.join(system.HOME, "code")) == "~" + os.sep + "code"


def test_short_path_leaves_other_paths():
    sibling = system.HOME + "-altro"  # stesso prefisso, cartella diversa
    assert short_path(sibling) == sibling
    assert short_path(None) == ""


@pytest.mark.skipif(not system.IS_WIN, reason="solo Windows")
def test_short_path_ignores_drive_letter_case():
    lowered = system.HOME[0].lower() + system.HOME[1:]
    assert short_path(lowered + "\\code") == "~\\code"


def test_same_or_inside():
    base = os.path.join("a", "b")
    assert same_or_inside(base, base)
    assert same_or_inside(os.path.join(base, "c"), base)
    assert not same_or_inside(base + "c", base)


def test_redact_url():
    assert redact_url("http://mario:segreta@server:8080") == "http://***@server:8080"
    assert redact_url("http://server:8080") == "http://server:8080"


@pytest.mark.parametrize(("args", "expected"), [
    (["--password", "abc"], ["--password", "***"]),
    (["--api-key=abc"], ["--api-key=***"]),
    (["--token", "--verbose"], ["--token", "--verbose"]),
    (["DB_PASSWORD=abc"], ["DB_PASSWORD=***"]),
    (["postgres://u:p@host/db"], ["postgres://***@host/db"]),
])
def test_redact_args(args, expected):
    assert redact_args(args) == expected


def test_pretty_cmd():
    assert pretty_cmd([], "nome") == "nome"
    long_path = "/molto/lungo/percorso/che/supera/il/limite/server.js"
    assert pretty_cmd(["node", long_path]) == "node …/server.js"
    cut = pretty_cmd(["x"] * 200, limit=20)
    assert len(cut) == 20
    assert cut.endswith("…")


@pytest.mark.skipif(system.IS_WIN, reason="solo Linux")
@pytest.mark.parametrize("original", [None, "/mie/librerie"])
def test_restore_env_removes_bundled_libraries(monkeypatch, original):
    monkeypatch.setattr(system.sys, "frozen", True, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/_MEI123")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", original or "")
    if original is None:
        monkeypatch.delenv("LD_LIBRARY_PATH_ORIG")
    system.restore_env()
    assert os.environ.get("LD_LIBRARY_PATH") == original
    assert "LD_LIBRARY_PATH_ORIG" not in os.environ

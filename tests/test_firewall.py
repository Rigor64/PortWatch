import pytest

from portwatch import firewall


@pytest.mark.parametrize(("states", "overall"), [
    (["on"], "on"),
    (["on", "off"], "partial"),
    (["off"], "off"),
    (["off", "unknown"], "unknown"),
    ([], "unknown"),
])
def test_overall_state(states, overall):
    assert firewall.overall_state([{"state": s} for s in states]) == overall


def test_parse_windows():
    package = "@{Microsoft.AAD.BrokerPlugin_1.0_neutral__abc?ms-resource://x/y}"
    result = firewall.parse_windows({
        "profiles": [
            {"name": "Domain", "enabled": "False", "inbound": "Block"},
            {"name": "Private", "enabled": "True", "inbound": "Allow"},
        ],
        "active": ["Private"],
        "products": ["Antivirus X"],
        "rules": [
            {"name": "uscita", "dir": 2, "action": 0, "protocol": 99, "profiles": 7},
            {"name": package, "dir": 1, "action": 1, "protocol": 6, "ports": "80", "profiles": 6},
        ],
    })
    assert result["overall"] == "on"  # conta solo il profilo in uso
    assert [t["state"] for t in result["tools"]] == ["off", "on", "unknown"]
    first, second = result["rules"]
    assert first["name"] == "Microsoft.AAD.BrokerPlugin"
    assert first["detail"] == package
    assert (first["action"], first["protocol"], first["profiles"]) == ("allow", "TCP", "Privata, Pubblica")
    assert (second["direction"], second["protocol"], second["ports"], second["profiles"]) == (
        "out", "99", "*", "Tutti")


def test_unreadable_windows_firewall(monkeypatch):
    monkeypatch.setattr(firewall, "run_cmd", lambda *a, **k: (1, "", "negato\naltro"))
    result = firewall._windows()
    assert result["overall"] == "unknown"
    assert "negato" in result["notes"][0]


@pytest.mark.parametrize(("output", "state"), [
    ("-P INPUT ACCEPT\n-P OUTPUT ACCEPT\n", "off"),
    ("-P INPUT DROP\n", "on"),
    ("-P INPUT ACCEPT\n-A INPUT -p tcp -j DROP\n", "on"),
])
def test_iptables(monkeypatch, output, state):
    monkeypatch.setattr(firewall, "_find", lambda name: name)
    monkeypatch.setattr(firewall, "run_cmd", lambda *a, **k: (0, output, ""))
    assert firewall._iptables(True)[0]["state"] == state


def test_linux_without_root_notes_sudo(monkeypatch):
    monkeypatch.setattr(firewall, "_find", lambda name: None)
    monkeypatch.setattr(firewall, "is_elevated", lambda: False)
    result = firewall._linux()
    assert result["tools"] == []
    assert any("sudo" in n for n in result["notes"])

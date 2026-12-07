"""Stato e regole del firewall (sola lettura) su Windows e Linux."""

import json
import re
import shutil
from pathlib import Path

from .system import IS_LINUX, IS_WIN, is_elevated, run_cmd

# Si usano PowerShell e COM invece di netsh, il cui output cambia con la lingua del sistema.
_PS_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$profiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore | ForEach-Object {
  @{ name = "$($_.Name)"; enabled = "$($_.Enabled)"; inbound = "$($_.DefaultInboundAction)" } })
$active = @(Get-NetConnectionProfile | ForEach-Object { "$($_.NetworkCategory)" })
$products = @(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName FirewallProduct |
  ForEach-Object { "$($_.displayName)" })
$rules = @((New-Object -ComObject HNetCfg.FwPolicy2).Rules | Where-Object { $_.Enabled } |
  ForEach-Object { @{ name = "$($_.Name)"; dir = [int]$_.Direction; action = [int]$_.Action;
    protocol = [int]$_.Protocol; ports = "$($_.LocalPorts)"; program = "$($_.ApplicationName)";
    profiles = [long]$_.Profiles } })
@{ profiles = $profiles; active = $active; products = $products; rules = $rules } |
  ConvertTo-Json -Depth 4 -Compress
"""

PROTOCOLS = {1: "ICMPv4", 6: "TCP", 17: "UDP", 58: "ICMPv6", 256: "Tutti"}
# regole delle app dello Store: @{Nome_versione_arch__editore?ms-resource://...}
_PACKAGE_NAME = re.compile(r"^@\{([^_?}]+)_[^?}]*\?ms-resource:")


def collect():
    if IS_WIN:
        return _windows()
    if IS_LINUX:
        return _linux()
    return _result(notes=["Lettura del firewall non supportata su questo sistema."])


def overall_state(tools):
    states = {t["state"] for t in tools}
    if "on" in states:
        return "partial" if "off" in states else "on"
    if "off" in states and "unknown" not in states:
        return "off"
    return "unknown"


def _result(tools=None, rules=None, raw=None, notes=None):
    tools = tools or []
    return {"overall": overall_state(tools), "tools": tools, "rules": rules or [],
            "raw": raw or [], "notes": notes or []}


# ----------------------------------------------------------------------------- Windows

def _windows():
    code, out, err = run_cmd(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_SCRIPT], timeout=60
    )
    try:
        data = json.loads(out)
    except ValueError:
        reason = (err.strip().splitlines() or [f"codice {code}"])[0]
        return _result(notes=[f"Impossibile leggere Windows Firewall: {reason}"])
    return parse_windows(data)


def parse_windows(data):
    labels = {"Domain": "Dominio", "Private": "Privata", "Public": "Pubblica",
              "DomainAuthenticated": "Dominio"}
    active = {labels.get(a, a) for a in data.get("active") or []}
    tools, in_use = [], []
    for p in data.get("profiles") or []:
        name = labels.get(p["name"], p["name"])
        on = p["enabled"] in ("True", "1")
        inbound = "consentite" if p["inbound"] == "Allow" else "bloccate"
        tool = {
            "name": f"Windows Firewall · rete {name}",
            "state": "on" if on else "off",
            "active": name in active,
            "detail": f"Connessioni in entrata senza regola: {inbound}" if on else "Disattivato",
        }
        tools.append(tool)
        if tool["active"]:
            in_use.append(tool)
    for product in data.get("products") or []:
        tools.append({"name": product, "state": "unknown", "active": True,
                      "detail": "Firewall di terze parti registrato in Sicurezza di Windows"})
    rules = [_windows_rule(r) for r in data.get("rules") or []]
    rules.sort(key=lambda r: (r["direction"] != "in", r["name"].lower()))
    result = _result(tools, rules)
    # lo stato complessivo riguarda i profili delle reti attualmente in uso
    if in_use:
        result["overall"] = overall_state(in_use)
    return result


def _windows_rule(r):
    mask = r.get("profiles", 0)
    names = [n for bit, n in ((1, "Dominio"), (2, "Privata"), (4, "Pubblica")) if mask & bit]
    full = r.get("name", "")
    package = _PACKAGE_NAME.match(full)
    return {
        "name": package.group(1) if package else full,
        "detail": full if package else "",
        "direction": "in" if r.get("dir") == 1 else "out",
        "action": "allow" if r.get("action") == 1 else "block",
        "protocol": PROTOCOLS.get(r.get("protocol"), str(r.get("protocol"))),
        "ports": r.get("ports") or "*",
        "program": r.get("program") or "",
        "profiles": "Tutti" if len(names) == 3 else ", ".join(names),
    }


# ----------------------------------------------------------------------------- Linux

def _find(name):
    return shutil.which(name) or shutil.which(name, path="/usr/sbin:/sbin:/usr/bin:/bin")


def _linux():
    tools, raw, notes = [], [], []
    root = is_elevated()
    for check in (_ufw, _firewalld, _nftables, _iptables):
        tool, text = check(root)
        if tool:
            tools.append(tool)
        if text:
            raw.append(text)
    if not tools:
        notes.append("Nessun firewall riconosciuto (ufw, firewalld, nftables, iptables).")
    if not root:
        notes.append("Per leggere le regole complete apri PortWatch come amministratore (dalle Impostazioni) o con sudo.")
    return _result(tools, raw=raw, notes=notes)


def _tool(name, state, detail):
    return {"name": name, "state": state, "active": True, "detail": detail}


def _ufw(root):
    exe = _find("ufw")
    if not exe:
        return None, None
    if root:
        code, out, _ = run_cmd(["env", "LC_ALL=C", exe, "status", "verbose"])
        if code == 0:
            on = "Status: active" in out
            return (_tool("ufw", "on" if on else "off", "Attivo" if on else "Disattivato"),
                    {"title": "ufw status verbose", "text": out.strip()})
    try:
        conf = Path("/etc/ufw/ufw.conf").read_text(encoding="utf-8")
    except OSError:
        return _tool("ufw", "unknown", "Installato, stato non leggibile senza sudo"), None
    on = bool(re.search(r"(?mi)^\s*ENABLED\s*=\s*yes", conf))
    return _tool("ufw", "on" if on else "off", "Attivo" if on else "Disattivato"), None


def _firewalld(root):
    exe = _find("firewall-cmd")
    if not exe:
        return None, None
    _, out, err = run_cmd([exe, "--state"])
    state = (out + err).strip()
    if "not running" in state:
        return _tool("firewalld", "off", "Non in esecuzione"), None
    if state != "running":
        return _tool("firewalld", "unknown", "Stato non leggibile"), None
    code, rules, _ = run_cmd([exe, "--list-all"])
    text = {"title": "firewall-cmd --list-all", "text": rules.strip()} if code == 0 else None
    return _tool("firewalld", "on", "In esecuzione"), text


def _nftables(root):
    exe = _find("nft")
    if not exe:
        return None, None
    if not root:
        return _tool("nftables", "unknown", "Regole leggibili solo con sudo"), None
    code, out, _ = run_cmd([exe, "list", "ruleset"])
    if code != 0:
        return _tool("nftables", "unknown", "Regole non leggibili"), None
    on = bool(out.strip())
    detail = "Regole presenti" if on else "Nessuna regola"
    return (_tool("nftables", "on" if on else "off", detail),
            {"title": "nft list ruleset", "text": out.strip()} if on else None)


def _iptables(root):
    exe = _find("iptables")
    if not exe:
        return None, None
    if not root:
        return _tool("iptables", "unknown", "Regole leggibili solo con sudo"), None
    code, out, _ = run_cmd([exe, "-S"])
    if code != 0:
        return _tool("iptables", "unknown", "Regole non leggibili"), None
    lines = out.strip().splitlines()
    on = any(not re.match(r"^-P \S+ ACCEPT$", line) for line in lines)
    detail = "Regole presenti" if on else "Nessuna restrizione"
    return (_tool("iptables", "on" if on else "off", detail),
            {"title": "iptables -S", "text": out.strip()})

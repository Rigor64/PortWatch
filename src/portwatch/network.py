"""Socket TCP/UDP, classificazione degli indirizzi e interfacce di rete."""

import ipaddress
import socket

import psutil

KNOWN_PORTS = {
    20: "FTP dati", 21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 67: "DHCP",
    68: "DHCP", 80: "HTTP", 110: "POP3", 123: "NTP", 135: "RPC Windows", 137: "NetBIOS",
    138: "NetBIOS", 139: "NetBIOS", 143: "IMAP", 443: "HTTPS", 445: "Condivisione file (SMB)",
    465: "SMTPS", 500: "VPN IPsec", 587: "SMTP", 631: "Stampa (IPP)", 993: "IMAPS",
    995: "POP3S", 1080: "Proxy SOCKS", 1194: "OpenVPN", 1433: "SQL Server", 1521: "Oracle",
    1900: "UPnP", 3000: "Server di sviluppo", 3128: "Proxy HTTP", 3306: "MySQL",
    3389: "Desktop remoto", 4200: "Angular", 5000: "Server di sviluppo", 5040: "Servizio Windows",
    5173: "Vite", 5353: "mDNS", 5355: "LLMNR", 5432: "PostgreSQL", 5672: "RabbitMQ",
    5900: "VNC", 6379: "Redis", 8000: "Server di sviluppo", 8080: "HTTP alternativo",
    8443: "HTTPS alternativo", 8888: "Jupyter", 9050: "Proxy Tor", 9200: "Elasticsearch",
    11434: "Ollama", 27017: "MongoDB", 51820: "WireGuard",
}
VPN_PREFIXES = ("tun", "tap", "wg", "ppp", "nordlynx", "zt")
VPN_HINTS = ("vpn", "wireguard", "tailscale", "zerotier")
VIRTUAL_HINTS = ("docker", "veth", "virbr", "vmware", "vmnet", "virtualbox", "br-", "hyper-v", "wsl")


def parse_ip(addr):
    try:
        ip = ipaddress.ip_address(addr.split("%")[0])
    except (ValueError, AttributeError):
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def bind_scope(addrs):
    """Chi può raggiungere una porta in ascolto: 'local', 'iface' o 'all'."""
    scope = "local"
    for a in addrs:
        ip = parse_ip(a)
        if ip is None or ip.is_unspecified:
            return "all"
        if not ip.is_loopback:
            scope = "iface"
    return scope


def remote_scope(addr):
    """Dove si trova l'altro capo di una connessione: 'local', 'lan' o 'internet'."""
    ip = parse_ip(addr)
    if ip is None:
        return ""
    if ip.is_loopback or ip.is_unspecified:
        return "local"
    if ip.is_private or ip.is_link_local or not ip.is_global:
        return "lan"
    return "internet"


def raw_sockets(snap):
    """([(pid | None, conn)], vista_parziale) di tutti i socket internet visibili."""
    try:
        return [(c.pid, c) for c in psutil.net_connections("inet")], False
    except (psutil.AccessDenied, OSError):
        pass
    # permessi insufficienti per la vista globale: interroga i processi uno per uno
    out = []
    for pid, info in snap.procs.items():
        try:
            out += [(pid, c) for c in info["_p"].net_connections("inet")]
        except (psutil.Error, OSError):
            continue
    return out, True


def classify(procs, raw):
    """Divide i socket in porte aperte (aggregate per porta e processo) e connessioni."""
    ports, conns = {}, []
    for pid, c in raw:
        if not c.laddr:
            continue
        pid = pid or None
        proto = "TCP" if c.type == socket.SOCK_STREAM else "UDP"
        ip, port = c.laddr[0], c.laddr[1]
        listening = c.status == psutil.CONN_LISTEN if proto == "TCP" else not c.raddr
        if listening:
            entry = ports.setdefault((proto, port, pid), {
                "proto": proto, "port": port, "pid": pid, "addrs": set(),
                "service": KNOWN_PORTS.get(port, ""), **_owner(procs, pid),
            })
            entry["addrs"].add(ip)
        elif c.raddr:
            rip, rport = c.raddr[0], c.raddr[1]
            conns.append({
                "proto": proto, "laddr": ip, "lport": port, "raddr": rip, "rport": rport,
                "status": c.status if proto == "TCP" else "", "pid": pid,
                "where": remote_scope(rip), "service": KNOWN_PORTS.get(rport, ""),
                **_owner(procs, pid),
            })
    port_list = [
        {**e, "addrs": sorted(e["addrs"]), "scope": bind_scope(e["addrs"])} for e in ports.values()
    ]
    port_list.sort(key=lambda e: (e["port"], e["proto"], e["pid"] or 0))
    conns.sort(key=lambda c: (c["where"] != "internet", c["process"].lower(), c["raddr"], c["rport"]))
    return port_list, conns


def _owner(procs, pid):
    info = procs.get(pid) or {}
    return {"process": info.get("name") or "", "user": info.get("username") or ""}


def tcp_listeners(raw):
    """{pid: {porta: {indirizzi}}} dei soli socket TCP in ascolto con PID noto."""
    out = {}
    for pid, c in raw:
        if pid and c.type == socket.SOCK_STREAM and c.status == psutil.CONN_LISTEN and c.laddr:
            out.setdefault(pid, {}).setdefault(c.laddr[1], set()).add(c.laddr[0])
    return out


def interface_kind(name):
    low = name.lower()
    if low == "lo" or "loopback" in low:
        return "loopback"
    if low.startswith(VPN_PREFIXES) or any(h in low for h in VPN_HINTS):
        return "vpn"
    if low.startswith("vethernet") or any(h in low for h in VIRTUAL_HINTS):
        return "virtuale"
    return "fisica"


def interfaces():
    try:
        addresses, stats = psutil.net_if_addrs(), psutil.net_if_stats()
    except OSError:
        return []
    out = []
    for name, addrs in addresses.items():
        ips = [a.address.split("%")[0] for a in addrs if a.family in (socket.AF_INET, socket.AF_INET6)]
        stat = stats.get(name)
        out.append({"name": name, "kind": interface_kind(name),
                    "up": bool(stat and stat.isup), "addrs": ips})
    out.sort(key=lambda i: (not i["up"], i["kind"] == "loopback", i["name"].lower()))
    return out

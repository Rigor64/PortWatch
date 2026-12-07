import socket
from types import SimpleNamespace

import psutil
import pytest

from portwatch import network


def sock(laddr, raddr=(), status=psutil.CONN_NONE, kind=socket.SOCK_STREAM):
    return SimpleNamespace(laddr=laddr, raddr=raddr, status=status, type=kind)


@pytest.mark.parametrize(("addrs", "scope"), [
    (["127.0.0.1", "::1"], "local"),
    (["127.0.0.1", "192.168.1.5"], "iface"),
    (["0.0.0.0"], "all"),
    (["::"], "all"),
    (["::ffff:127.0.0.1"], "local"),
])
def test_bind_scope(addrs, scope):
    assert network.bind_scope(addrs) == scope


@pytest.mark.parametrize(("addr", "where"), [
    ("127.0.0.1", "local"),
    ("192.168.1.1", "lan"),
    ("fe80::1%12", "lan"),
    ("8.8.8.8", "internet"),
    ("non-un-ip", ""),
])
def test_remote_scope(addr, where):
    assert network.remote_scope(addr) == where


def test_classify_splits_ports_and_connections():
    procs = {10: {"name": "node", "username": "io"}}
    raw = [
        (10, sock(("127.0.0.1", 3000), status=psutil.CONN_LISTEN)),
        (10, sock(("::1", 3000), status=psutil.CONN_LISTEN)),
        (10, sock(("192.168.1.5", 5000), ("8.8.8.8", 443), psutil.CONN_ESTABLISHED)),
        (0, sock(("0.0.0.0", 53), kind=socket.SOCK_DGRAM)),
        (10, sock(())),
    ]
    ports, conns = network.classify(procs, raw)
    assert [(p["proto"], p["port"], p["pid"]) for p in ports] == [("UDP", 53, None), ("TCP", 3000, 10)]
    assert ports[1]["addrs"] == ["127.0.0.1", "::1"]
    assert ports[1]["scope"] == "local"
    assert ports[1]["process"] == "node"
    assert len(conns) == 1
    assert conns[0]["where"] == "internet"
    assert conns[0]["service"] == "HTTPS"


def test_tcp_listeners_ignores_udp_and_unknown_pid():
    raw = [
        (10, sock(("127.0.0.1", 3000), status=psutil.CONN_LISTEN)),
        (None, sock(("127.0.0.1", 3001), status=psutil.CONN_LISTEN)),
        (10, sock(("127.0.0.1", 53), kind=socket.SOCK_DGRAM)),
    ]
    assert network.tcp_listeners(raw) == {10: {3000: {"127.0.0.1"}}}


@pytest.mark.parametrize(("name", "kind"), [
    ("lo", "loopback"),
    ("wg0", "vpn"),
    ("Tailscale", "vpn"),
    ("vEthernet (WSL)", "virtuale"),
    ("docker0", "virtuale"),
    ("eth0", "fisica"),
])
def test_interface_kind(name, kind):
    assert network.interface_kind(name) == kind


def test_interfaces_reads_this_machine():
    assert all({"name", "kind", "up", "addrs"} <= set(i) for i in network.interfaces())

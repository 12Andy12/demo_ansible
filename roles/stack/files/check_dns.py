#!/usr/bin/env python3
"""Resolve public A records and compare them to the expected address."""

import ipaddress
import os
import socket
import struct
import sys

RESOLVERS = ("1.1.1.1", "8.8.8.8")


def is_global(ip):
    """
        Проверяет, является ли IP-адрес глобальным.
    """
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return bool(getattr(addr, "is_global", False))


def parse_name(data, offset, hops=0):
    """
        Парсит имя из данных DNS.
    """
    if hops > 20:
        raise ValueError("name pointer loop")
    labels = []
    pos = offset
    end = None
    while True:
        if pos >= len(data):
            raise ValueError("truncated name")
        length = data[pos]
        if length == 0:
            pos += 1
            if end is None:
                end = pos
            break
        if length & 0xC0 == 0xC0:
            if pos + 1 >= len(data):
                raise ValueError("truncated pointer")
            pointer = ((length & 0x3F) << 8) | data[pos + 1]
            if end is None:
                end = pos + 2
            rest, _ = parse_name(data, pointer, hops + 1)
            if rest:
                labels.append(rest)
            break
        if length & 0xC0:
            raise ValueError("bad label length")
        pos += 1
        label = data[pos:pos + length]
        if len(label) != length:
            raise ValueError("truncated label")
        labels.append(label.decode("ascii"))
        pos += length
    if end is None:
        end = pos
    return ".".join(labels), end


def parse_response(data, tid):
    """
        Парсит ответ DNS.
    """
    if len(data) < 12:
        raise ValueError("short response")
    got_tid, flags, qd, an, _ns, _ar = struct.unpack(">HHHHHH", data[:12])
    if got_tid != tid:
        raise ValueError("transaction id mismatch")
    rcode = flags & 0x000F
    if rcode != 0:
        raise ValueError("rcode {0}".format(rcode))
    if flags & 0x0200:
        raise ValueError("truncated response")
    offset = 12
    for _ in range(qd):
        _, offset = parse_name(data, offset)
        offset += 4
    ips = []
    cname = None
    for _ in range(an):
        _, offset = parse_name(data, offset)
        rtype, _rclass, _ttl, rdlen = struct.unpack(">HHIH", data[offset:offset + 10])
        offset += 10
        rdata = data[offset:offset + rdlen]
        offset += rdlen
        if rtype == 1 and rdlen == 4:
            ips.append(socket.inet_ntoa(rdata))
        elif rtype == 28 and rdlen == 16:
            ips.append(socket.inet_ntop(socket.AF_INET6, rdata))
        elif rtype == 5:
            cname, _ = parse_name(data, offset - rdlen)
    return ips, cname


def query(name, server, qtype=1, depth=0):
    """
        Запрашивает DNS.
    """
    if depth > 5:
        raise ValueError("too many CNAMEs for {0}".format(name))
    tid = 0x4242
    header = struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0)
    qname = b"".join(
        bytes([len(label)]) + label.encode("ascii") for label in name.split(".") if label
    ) + b"\x00"
    message = header + qname + struct.pack(">HH", qtype, 1)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(5)
        sock.sendto(message, (server, 53))
        data, _ = sock.recvfrom(2048)
    finally:
        sock.close()
    ips, cname = parse_response(data, tid)
    if ips:
        return ips
    if cname and cname != name:
        return query(cname, server, qtype, depth + 1)
    return []


def resolve(name, qtype=1):
    """
        Решает DNS.
    """
    errors = []
    for server in RESOLVERS:
        try:
            ips = query(name, server, qtype)
        except Exception as exc:
            errors.append("{0}: {1}".format(server, exc))
            continue
        if ips or qtype != 1:
            return ips
        errors.append("{0}: no A record".format(server))
    raise RuntimeError("; ".join(errors))


def check(expected, names):
    """
        Проверяет, что DNS указывает на этот хост.
    """
    if not is_global(expected):
        raise SystemExit("{0} is not a global IPv4 address".format(expected))
    errors = []
    for name in names:
        try:
            ips = resolve(name)
        except Exception as exc:
            errors.append("{0}: {1}".format(name, exc))
            continue
        if set(ips) != {expected}:
            errors.append("{0} -> {1}, expected {2}".format(name, ", ".join(ips), expected))
        else:
            print("{0} -> {1}".format(name, expected))
        try:
            aaaa = resolve(name, 28)
        except Exception as exc:
            errors.append("{0} AAAA: {1}".format(name, exc))
            continue
        if not aaaa:
            continue
        host_v6 = {
            ip for ip in os.environ.get("HOST_V6", "").split() if is_global(ip)
        }
        if set(aaaa) <= host_v6:
            print("{0} AAAA -> {1}".format(name, ", ".join(aaaa)))
        else:
            errors.append(
                "{0} AAAA -> {1}, which is not a global IPv6 address of this host".format(
                    name, ", ".join(aaaa)
                )
            )
    if errors:
        print("\n".join(errors), file=sys.stderr)
        print(
            "DNS is not pointing at this host. Do not continue: Caddy cannot issue a certificate.",
            file=sys.stderr,
        )
        return 1
    return 0


def main(argv):
    if len(argv) < 3:
        raise SystemExit("usage: check_dns.py <ip> <name>...")
    return check(argv[1], argv[2:])


if __name__ == "__main__":
    sys.exit(main(sys.argv))

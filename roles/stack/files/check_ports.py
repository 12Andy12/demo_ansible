#!/usr/bin/env python3
"""Fail if Postgres, Redis, RabbitMQ, the API, or MinIO listen outside loopback."""

import ipaddress
import socket
import sys

FORBIDDEN = {5432, 5672, 6379, 8000, 9000, 15672}


def decode_ip(hexip, ipv6):
    """
        Декодирует IP-адрес из шестнадцатеричного формата.
    """
    raw = bytes.fromhex(hexip)
    if not ipv6:
        return socket.inet_ntop(socket.AF_INET, raw[::-1])
    words = [raw[index:index + 4][::-1] for index in range(0, 16, 4)]
    return socket.inet_ntop(socket.AF_INET6, b"".join(words))


def listening_public(text, ipv6=False):
    """
        Проверяет, есть ли открытые порты на публичных IP-адресах.
    """
    found = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 4 or ":" not in parts[1]:
            continue
        local, state = parts[1], parts[3].upper()
        if state != "0A":
            continue
        ip_hex, port_hex = local.split(":", 1)
        port = int(port_hex, 16)
        if port not in FORBIDDEN:
            continue
        ip = decode_ip(ip_hex, ipv6)
        if not ipaddress.ip_address(ip).is_loopback:
            found.append("{0} is listening on {1}".format(port, ip))
    return found


def main():
    bad = []
    for path, ipv6 in (("/proc/net/tcp", False), ("/proc/net/tcp6", True)):
        try:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
        except OSError:
            continue
        bad.extend(listening_public(text, ipv6))
    if bad:
        print("\n".join(bad))
        return 1
    print("STATUS=ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

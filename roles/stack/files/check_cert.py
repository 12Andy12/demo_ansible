#!/usr/bin/env python3
"""Fail unless each hostname presents a publicly trusted certificate."""

import socket
import ssl
import sys


def issuer_text(cert):
    """
        Возвращает текст issuer сертификата.
    """
    parts = []
    for group in cert.get("issuer", ()):
        for key, value in group:
            parts.append("{0}={1}".format(key, value))
    return ", ".join(parts)


def check(host):
    """
        Проверяет, что сертификат для каждого хоста является публично доверенным.
    """
    context = ssl.create_default_context()
    try:
        with socket.create_connection((host, 443), timeout=20) as sock:
            with context.wrap_socket(sock, server_hostname=host) as secure:
                cert = secure.getpeercert()
    except (OSError, ssl.SSLError) as exc:
        raise SystemExit("{0}: certificate is not publicly trusted ({1})".format(host, exc)) from exc
    issuer = issuer_text(cert)
    if "caddy" in issuer.lower():
        raise SystemExit("{0}: certificate issuer is Caddy's local CA ({1})".format(host, issuer))
    subject = " ".join(value for group in cert.get("subject", ()) for _key, value in group)
    print("{0}: issuer {1}; subject {2}".format(host, issuer or "unknown", subject))


def main(argv):
    if len(argv) < 2:
        raise SystemExit("usage: check_cert.py <host>...")
    for host in argv[1:]:
        check(host)
    print("STATUS=ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

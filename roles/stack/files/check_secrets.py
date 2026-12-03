#!/usr/bin/env python3
"""Fail if vault values are empty, placeholders, or an invalid SECRET_KEY."""

import os
import re
import sys

PLACEHOLDERS = {
    "",
    "strong_password",
    "redis_strong_password",
    "minio_strong_password",
    "change_me",
    "changeme",
    "minio_user",
    "none",
    "null",
}

PLAIN = (
    "VAULT_POSTGRES_PASSWORD",
    "VAULT_REDIS_PASSWORD",
    "VAULT_S3_ACCESS_KEY",
    "VAULT_S3_SECRET_KEY",
    "VAULT_GRAFANA_ADMIN_PASSWORD",
    "VAULT_SMTP_USER",
    "VAULT_SMTP_PASSWORD",
)


def bad_token(value):
    """
        Проверяет, является ли токен невалидным.
    """
    return any(char in value for char in " \t\r\n#\"'{}")


def main():
    """
        Проверяет, есть ли ошибки в секретах.
    """
    errors = []
    for name in PLAIN:
        value = os.environ.get(name, "")
        if value.strip().lower() in PLACEHOLDERS or bad_token(value):
            errors.append(
                "{0} is empty, a placeholder from .env.example, or not a single token. "
                "Generate one with: python3 -c \"import secrets; print(secrets.token_urlsafe(32))\"".format(name)
            )
    secret = os.environ.get("VAULT_SECRET_KEY", "")
    if (
        not re.fullmatch(r"[0-9a-fA-F]{64,}", secret)
        or len(set(secret.lower())) < 10
        or bad_token(secret)
    ):
        errors.append(
            "VAULT_SECRET_KEY must be hex, at least 64 characters, with at least 10 different characters. "
            "python3 -c \"import secrets; print(secrets.token_hex(32))\""
        )
    coin = os.environ.get("VAULT_COIN_MARKET_CAP_API_KEY", "")
    if coin.strip().lower() in PLACEHOLDERS or bad_token(coin):
        errors.append(
            "VAULT_COIN_MARKET_CAP_API_KEY is empty. Put the real key in the vault; do not invent one."
        )
    if errors:
        print("\n".join(errors))
        return 1
    print("STATUS=ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

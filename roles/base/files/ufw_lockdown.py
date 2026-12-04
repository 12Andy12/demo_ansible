#!/usr/bin/env python3
"""Allow 22, 80, and 443/tcp. Keep WireGuard 51820/udp if present, but do not require it.

The WireGuard playbook opens 51820/udp. This script must not delete that rule on the
next site deploy, and it must not open 8010/tcp. Leave Docker's FORWARD policy accepting.
"""

import re
import subprocess
import sys

# 51820/udp is allowed so a later site deploy does not remove it and restart Docker.
# It is not required: the site can be compliant before WireGuard is installed.
ALLOWED_RULES = (
    ("22", "tcp"),
    ("80", "tcp"),
    ("443", "tcp"),
    ("51820", "udp"),
)
REQUIRED_PORTS = ("22", "80", "443")
POLICY_OK = {
    'DEFAULT_FORWARD_POLICY="ACCEPT"',
    "DEFAULT_FORWARD_POLICY='ACCEPT'",
    "DEFAULT_FORWARD_POLICY=ACCEPT",
}


def run(args):
    """
        Выполняет команду.
    """
    subprocess.check_call(args)


def read(args):
    """
        Читает вывод команды.
    """
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL)


def allowed_port(text):
    """
        Возвращает порт, если правило входит в разрешённый список.
    """
    for port, proto in ALLOWED_RULES:
        if re.search(r"\b{0}/{1}\b".format(port, proto), text):
            return port
    return None


def is_compliant(status_text, forward_policy):
    """
        Проверяет, соответствует ли фаервол правилам.
    """
    if "Status: active" not in status_text:
        return False
    if "Default: deny (incoming)" not in status_text:
        return False
    if "allow (outgoing)" not in status_text:
        return False
    if forward_policy.strip() not in POLICY_OK:
        return False
    found = set()
    for line in status_text.splitlines():
        if "LIMIT" in line:
            return False
        if "ALLOW" not in line:
            continue
        port = allowed_port(line)
        if port is None:
            return False
        found.add(port)
    return set(REQUIRED_PORTS) <= found


def set_forward_policy():
    """
        Устанавливает политику FORWARD на ACCEPT.
    """
    path = "/etc/default/ufw"
    with open(path, encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    replaced = False
    updated = []
    for line in lines:
        if line.startswith("DEFAULT_FORWARD_POLICY="):
            updated.append('DEFAULT_FORWARD_POLICY="ACCEPT"')
            replaced = True
        else:
            updated.append(line)
    if not replaced:
        updated.append('DEFAULT_FORWARD_POLICY="ACCEPT"')
    text = "\n".join(updated) + "\n"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def delete_extra_allows():
    """
        Удаляет лишние правила ALLOW.
    """
    numbered = read(["ufw", "status", "numbered"])
    delete_nums = []
    for line in numbered.splitlines():
        match = re.match(r"\[\s*(\d+)\]\s+(.*)$", line)
        if not match:
            continue
        number, rest = int(match.group(1)), match.group(2)
        if "ALLOW" not in rest and "LIMIT" not in rest:
            continue
        if "LIMIT" in rest:
            delete_nums.append(number)
            continue
        if allowed_port(rest):
            continue
        delete_nums.append(number)
    for number in reversed(delete_nums):
        run(["ufw", "--force", "delete", str(number)])


def apply(was_active):
    """
        Применяет правила фаервола.
    """
    set_forward_policy()
    run(["ufw", "allow", "22/tcp"])
    run(["ufw", "--force", "default", "deny", "incoming"])
    run(["ufw", "--force", "default", "allow", "outgoing"])
    run(["ufw", "allow", "80/tcp"])
    run(["ufw", "allow", "443/tcp"])
    delete_extra_allows()
    if was_active:
        run(["ufw", "reload"])
    else:
        run(["ufw", "--force", "enable"])


def main():
    status = read(["ufw", "status", "verbose"])
    policy = ""
    try:
        with open("/etc/default/ufw", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("DEFAULT_FORWARD_POLICY="):
                    policy = line.strip()
    except OSError:
        policy = ""
    if is_compliant(status, policy):
        print("STATUS=ok")
        return
    apply("Status: active" in status)
    print("STATUS=updated")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print("ufw command failed: {0}".format(exc.cmd), file=sys.stderr)
        sys.exit(exc.returncode or 1)

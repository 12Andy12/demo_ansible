#!/usr/bin/env python3
"""Allow only 22, 80, and 443/tcp. Leave Docker's FORWARD policy accepting."""

import re
import subprocess
import sys

ALLOWED_PORTS = ("22", "80", "443")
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
        match = re.search(r"\b(22|80|443)/tcp\b", line)
        if not match:
            return False
        found.add(match.group(1))
    return set(ALLOWED_PORTS) <= found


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
        if re.search(r"\b(22|80|443)/tcp\b", rest) and "ALLOW" in rest:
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

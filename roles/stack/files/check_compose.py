#!/usr/bin/env python3
"""Fail unless each compose project is in the expected state."""

import json
import os
import re
import subprocess
import sys


def field(row, *names):
    """
        Возвращает значение поля из строки.
    """
    folded = {str(key).lower(): value for key, value in row.items()}
    for name in names:
        if name in row:
            return row[name]
        if name.lower() in folded:
            return folded[name.lower()]
    return None


def load_ps(raw):
    """
        Загружает строку в JSON.
    """
    raw = raw.strip()
    if not raw:
        return []
    if raw.startswith("["):
        return json.loads(raw)
    rows = []
    for line in raw.splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def state_of(row):
    """
        Возвращает состояние сервиса.
    """
    state = str(field(row, "State") or "").strip().lower()
    if state:
        return state
    status = str(field(row, "Status") or "").lower()
    if status.startswith("up"):
        return "running"
    if status.startswith("exit"):
        return "exited"
    return state


def health_of(row):
    """
        Возвращает состояние здоровья сервиса.
    """
    health = str(field(row, "Health") or "").strip().lower()
    if health:
        return health
    status = str(field(row, "Status") or "")
    match = re.search(r"\((healthy|unhealthy|starting)\)", status, re.I)
    return match.group(1).lower() if match else ""


def exit_code_of(row):
    """
        Возвращает код выхода сервиса.
    """
    raw = field(row, "ExitCode")
    if raw is not None and raw != "":
        return int(raw)
    status = str(field(row, "Status") or "")
    match = re.search(r"Exited \((\d+)\)", status)
    return int(match.group(1)) if match else None


def identifies(row, expected):
    """
        Проверяет, соответствует ли сервис ожидаемому.
    """
    service = str(field(row, "Service") or "")
    image = str(field(row, "Image") or "").lower()
    service_ok = service == expected["service"]
    needle = str(expected.get("image_contains") or "").lower()
    image_ok = bool(needle) and needle in image
    if expected.get("match") == "service_or_image":
        return service_ok or image_ok
    return service_ok


def pick(rows):
    """
        Выбирает сервис из списка.
    """
    if len(rows) == 1:
        return rows[0]
    return sorted(rows, key=lambda row: str(field(row, "CreatedAt") or ""))[-1]


def project_errors(project, docker):
    """
        Проверяет, есть ли ошибки в проекте.
    """
    dest = project["dest"]
    name = project["name"]
    env = os.environ.copy()
    env.pop("COMPOSE_PROJECT_NAME", None)
    try:
        raw = subprocess.check_output(
            [docker, "compose", "ps", "-a", "--format", "json"],
            cwd=dest,
            env=env,
            text=True,
            stderr=subprocess.STDOUT,
        )
    except subprocess.CalledProcessError as exc:
        return ["{0}: docker compose ps failed:\n{1}".format(name, exc.output)]
    try:
        rows = load_ps(raw)
    except json.JSONDecodeError:
        return ["{0}: docker compose ps did not return JSON:\n{1}".format(name, raw)]

    errors = []
    for row in rows:
        got = field(row, "Project")
        if got and got != name:
            errors.append("{0}: compose project is {1}, expected {2}".format(field(row, "Service"), got, name))
    for expected in project["services"]:
        found = [row for row in rows if identifies(row, expected)]
        label = expected["service"]
        if not found:
            seen = ", ".join(
                "{0} ({1})".format(field(row, "Service"), field(row, "Image")) for row in rows
            ) or "none"
            errors.append("{0}: missing service {1}; have {2}".format(name, label, seen))
            continue
        row = pick(found)
        state = state_of(row)
        if state != expected["state"]:
            errors.append("{0}/{1}: state {2}, expected {3}".format(name, label, state or "unknown", expected["state"]))
        if "health" in expected:
            health = health_of(row)
            if health != expected["health"]:
                errors.append("{0}/{1}: health {2}, expected {3}".format(name, label, health or "none", expected["health"]))
        if "exit_code" in expected:
            code = exit_code_of(row)
            if code != int(expected["exit_code"]):
                errors.append("{0}/{1}: exit {2}, expected {3}".format(name, label, code, expected["exit_code"]))
    return errors


def main():
    projects = json.loads(os.environ["COMPOSE_CHECKS"])
    docker = os.environ.get("DOCKER", "/usr/bin/docker")
    errors = []
    for project in projects:
        errors.extend(project_errors(project, docker))
    if errors:
        print("\n".join(errors))
        return 1
    print("STATUS=ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

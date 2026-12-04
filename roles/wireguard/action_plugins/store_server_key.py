"""Сохраняет приватный ключ сервера в ansible-vault. В git файл не попадает."""

from __future__ import annotations

import os
import re
import tempfile

from ansible.errors import AnsibleActionFail
from ansible.module_utils.common.text.converters import to_bytes, to_text
from ansible.parsing.vault import is_encrypted
from ansible.plugins.action import ActionBase

KEY_RE = re.compile(r"^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=$")
STORED_KEY_RE = re.compile(
    r'(?m)^vault_wireguard_server_private_key:\s*"([^"]+)"\s*$'
)
DEST_SUFFIX = "/inventory/group_vars/all/wireguard_server_key.yml"


def validate_private_key(private_key):
    """
        Проверяет, что строка похожа на приватный ключ WireGuard.
    """
    key = to_text(private_key).strip()
    if not KEY_RE.match(key):
        raise AnsibleActionFail("server private key does not look like a WireGuard key")
    return key


def vault_plaintext(private_key):
    """
        Собирает YAML, который будет зашифрован ansible-vault.
    """
    return (
        "---\n"
        "# Generated on the server by playbooks/wireguard.yml. Do not commit.\n"
        'vault_wireguard_server_private_key: "{0}"\n'.format(private_key)
    )


def read_stored_key(decrypted_text):
    """
        Достаёт ключ из расшифрованного YAML. Чужой формат не принимает.
    """
    match = STORED_KEY_RE.search(to_text(decrypted_text))
    if not match:
        raise AnsibleActionFail(
            "wireguard_server_key.yml does not contain vault_wireguard_server_private_key"
        )
    return validate_private_key(match.group(1))


def atomic_write(dest, payload):
    """
        Пишет файл рядом с dest и заменяет его. Временный файл не остаётся.
    """
    directory = os.path.dirname(dest)
    fd, tmp = tempfile.mkstemp(prefix=".wireguard_server_key.", dir=directory)
    try:
        os.write(fd, payload)
        os.fsync(fd)
        os.fchmod(fd, 0o600)
        os.close(fd)
        fd = None
        os.chmod(tmp, 0o600)
        os.replace(tmp, dest)
    except Exception:
        if fd is not None:
            os.close(fd)
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    os.chmod(dest, 0o600)


class ActionModule(ActionBase):
    """Пишет inventory/group_vars/all/wireguard_server_key.yml через уже введённый пароль vault."""

    TRANSFERS_FILES = False

    def run(self, tmp=None, task_vars=None):
        if task_vars is None:
            task_vars = {}
        result = super().run(tmp, task_vars)
        result.update(changed=False, failed=False)

        dest = self._task.args.get("dest")
        if not dest:
            raise AnsibleActionFail("dest is required")
        dest = os.path.abspath(to_text(dest))
        if not dest.endswith(DEST_SUFFIX):
            raise AnsibleActionFail("refusing to write the server private key outside the inventory vault file")

        private_key = validate_private_key(self._task.args.get("private_key", ""))
        vault = self._loader._vault
        if not vault.secrets:
            raise AnsibleActionFail(
                "No vault secret is loaded. Run the playbook with --ask-vault-pass "
                "so the server private key can be stored with ansible-vault."
            )

        existing = self._read_existing(dest, vault)
        if existing is not None:
            if existing == private_key:
                return result
            raise AnsibleActionFail(
                "The private key on the server and inventory/group_vars/all/wireguard_server_key.yml "
                "differ. Refusing to overwrite either."
            )

        if self._task.check_mode:
            result["changed"] = True
            return result

        encrypted = vault.encrypt(vault_plaintext(private_key))
        try:
            atomic_write(dest, to_bytes(encrypted))
        except OSError as exc:
            raise AnsibleActionFail("could not write the vault file: {0}".format(exc)) from exc
        if not is_encrypted(open(dest, "rb").read()):
            os.unlink(dest)
            raise AnsibleActionFail("vault file was written without ansible-vault encryption")
        result["changed"] = True
        return result

    def _read_existing(self, dest, vault):
        if not os.path.exists(dest):
            return None
        if os.path.isdir(dest):
            raise AnsibleActionFail("{0} is a directory".format(dest))
        raw = open(dest, "rb").read()
        if not is_encrypted(raw):
            raise AnsibleActionFail(
                "{0} exists but is not ansible-vault encrypted. Refusing to leave the private key in plaintext.".format(
                    dest
                )
            )
        return read_stored_key(vault.decrypt(raw))

"""Encryption at rest for the database's catalog (agents, skills, MCP servers, workflows), team YAMLs and
providers.yaml, with a secret only you hold.

The secret is read from a file (AGENTIC_OS_DB_KEY_FILE, else ~/.config/agentic-os/db.key if it exists), never from the
page or the logs. A key is derived from it with scrypt and a random salt kept in the database (the salt isn't secret),
and each value is sealed with Fernet (AES-128-CBC plus an HMAC, from `cryptography`): without the secret the columns
read as random text, and a changed value is detected. Stored values start with "enc1:"; older plain values are still
read, and the store seals them when it opens with a key. Lose the secret and the sealed values can't be recovered:
the bundled skills, agents and teams come back from the files, but your additions don't."""
import base64
import os
from pathlib import Path

PREFIX = "enc1:"
CHECK = "agentic-os vault check"


def key_file():
    env = os.environ.get("AGENTIC_OS_DB_KEY_FILE")
    if env:
        return Path(env).expanduser()
    default = Path("~/.config/agentic-os/db.key").expanduser()
    return default if default.exists() else None


def load_secret():
    """The secret from the key file, or None when encryption isn't set up. A named file that's missing, empty or
    readable by others is an error rather than a silent fall-back to plain text."""
    path = key_file()
    if path is None:
        return None
    if not path.is_file():
        raise ValueError(f"The database key file {path} doesn't exist.")
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise ValueError(f"The database key file {path} can be read by others: run chmod 600 on it.")
    secret = path.read_bytes().strip()
    if len(secret) < 12:
        raise ValueError(f"The database key in {path} is too short: use at least 12 characters.")
    return secret


class Vault:
    def __init__(self, secret, salt):
        from cryptography.fernet import Fernet
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
        key = Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(secret)
        self._f = Fernet(base64.urlsafe_b64encode(key))

    def seal(self, text):
        if text is None:
            return None
        return PREFIX + self._f.encrypt(text.encode()).decode()

    def open(self, value):
        """A sealed value's text; a plain (older) value as it is."""
        if not isinstance(value, str) or not value.startswith(PREFIX):
            return value
        return self._f.decrypt(value[len(PREFIX):].encode()).decode()


def sealed(value):
    return isinstance(value, str) and value.startswith(PREFIX)

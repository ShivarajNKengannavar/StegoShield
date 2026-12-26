"""Signing keys, kept out of the code and out of git."""
import os
import secrets

SECRETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".secrets")


def get_secret(name):
    """Use the environment variable if set, otherwise a random key saved on this computer."""
    value = os.environ.get(name)
    if value:
        return value

    os.makedirs(SECRETS_DIR, exist_ok=True)
    path = os.path.join(SECRETS_DIR, name)
    try:
        with open(path, "x", encoding="utf-8") as f:
            f.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    with open(path, encoding="utf-8") as f:
        value = f.read().strip()
    if not value:
        raise RuntimeError(f"{path} is empty. Delete it to create a new key.")
    return value

"""Create an ignored local Compose password file without displaying its contents."""

import os
import secrets
from pathlib import Path


def main():
    path = Path(__file__).parent / "secrets/postgres_password"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print("Local PostgreSQL password file already exists; left unchanged.")
        return
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        output.write(secrets.token_urlsafe(32) + "\n")
    print("Created ignored docker/secrets/postgres_password. Restrict its Windows ACL if needed.")


if __name__ == "__main__":
    main()

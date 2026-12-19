"""Create an ignored local Compose password file without displaying its contents."""

import os
import secrets
from pathlib import Path


def main():
    for name in ("postgres_password", "redis_password"):
        path = Path(__file__).parent / "secrets" / name
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            path.chmod(0o444)
            print(f"Local {name} contents unchanged; mounted-file read permissions applied.")
            continue
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            output.write(secrets.token_urlsafe(32) + "\n")
        # File-backed Compose secrets retain host mode. The private parent
        # protects host access; mounted files must be readable by service UIDs.
        path.chmod(0o444)
        print(f"Created ignored docker/secrets/{name}. Restrict its Windows ACL if needed.")


if __name__ == "__main__":
    main()

"""Generate private credentials once for the optional local Langfuse profile."""

import os
import secrets
import sys
from pathlib import Path

from sqlalchemy.engine import URL


def initialize(path: Path) -> bool:
    """Never rotate an existing stack's credentials; preserve its login and database volumes."""
    values = {
        "LANGFUSE_BASE_URL": "http://127.0.0.1:53000",
        "LANGFUSE_PUBLIC_KEY": f"pk-lf-{secrets.token_hex(16)}",
        "LANGFUSE_SECRET_KEY": f"sk-lf-{secrets.token_hex(32)}",
        **{
            name: secrets.token_hex(32)
            for name in (
                "LF_POSTGRES_PASSWORD",
                "LF_CLICKHOUSE_PASSWORD",
                "LF_REDIS_PASSWORD",
                "LF_MINIO_PASSWORD",
                "LF_SALT",
                "LF_ENCRYPTION_KEY",
                "LF_NEXTAUTH_SECRET",
                "LF_LOGIN_PASSWORD",
            )
        },
    }
    values["LF_DATABASE_URL"] = URL.create(
        "postgresql",
        username="langfuse",
        password=values["LF_POSTGRES_PASSWORD"],
        host="lf-postgres",
        database="langfuse",
    ).render_as_string(hide_password=False)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write("# Local-only generated secrets. Do not commit or share.\n")
        stream.writelines(f"{key}={value}\n" for key, value in values.items())
    return True


def main() -> None:
    """Run from relay/; report the path without printing any credentials."""
    created = initialize(Path(".env.observability"))
    sys.stdout.write("Created .env.observability\n" if created else "Kept .env.observability\n")


if __name__ == "__main__":
    main()

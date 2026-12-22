"""Create local-only MCP credentials without replacing any configured token."""

from pathlib import Path
from secrets import token_urlsafe


def ensure_local_token(path: Path) -> None:
    """Fill an absent or blank token once and keep the local settings private."""
    content = path.read_text(encoding="utf-8")
    path.chmod(0o600)
    lines = content.splitlines()
    for index, line in enumerate(lines):
        if line.startswith("INTERNAL_SERVICE_TOKEN="):
            if line.partition("=")[2].strip().strip("\"'"):
                return
            lines[index] = f"INTERNAL_SERVICE_TOKEN={token_urlsafe(32)}"
            break
    else:
        lines.append(f"INTERNAL_SERVICE_TOKEN={token_urlsafe(32)}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    ensure_local_token(Path(".env"))

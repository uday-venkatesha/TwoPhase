"""Create a private local signing key once, preserving the owner's configured credentials."""

from pathlib import Path
from secrets import token_urlsafe


def ensure_signing_key(path: Path) -> None:
    """Fill only a missing or blank gateway key and never print its value."""
    content = path.read_text(encoding="utf-8")
    path.chmod(0o600)
    lines = content.splitlines()
    for index, line in enumerate(lines):
        if line.startswith("API_SIGNING_KEY="):
            if line.partition("=")[2].strip().strip("\"'"):
                return
            lines[index] = "API_SIGNING_KEY=" + token_urlsafe(48)
            break
    else:
        lines.append("API_SIGNING_KEY=" + token_urlsafe(48))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    ensure_signing_key(Path(".env"))

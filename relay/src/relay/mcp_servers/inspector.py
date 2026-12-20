"""Launch the pinned development Inspector without putting service credentials in arguments."""

import json
import os
from pathlib import Path

from relay.config import Settings
from relay.mcp_servers.app import SERVER_PORTS


def write_config(settings: Settings, path: Path) -> None:
    """Write a private, ignored session catalog for the three local MCP servers."""
    if settings.internal_service_token is None:
        raise ValueError("INTERNAL_SERVICE_TOKEN is required; run make setup")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "mcpServers": {
            name: {
                "type": "streamable-http",
                "url": f"http://127.0.0.1:{port}/mcp",
                "headers": {
                    "Authorization": f"Bearer {settings.internal_service_token.get_secret_value()}"
                },
                "protocolEra": "modern",
            }
            for name, port in SERVER_PORTS.items()
        }
    }
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        os.fchmod(stream.fileno(), 0o600)
        json.dump(payload, stream, indent=2)
        stream.write("\n")


def main() -> None:
    """Keep Inspector state in this checkout, with memory-only secret storage and loopback HTTP."""
    settings = Settings()
    project = settings.project_dir.resolve()
    path = project / ".cache/inspector/servers.json"
    write_config(settings, path)
    env = {
        **os.environ,
        "MCP_STORAGE_DIR": str(path.parent / "state"),
        "MCP_INSPECTOR_SECRET_STORE": "memory",
        "HOST": "127.0.0.1",
        "MCP_AUTO_OPEN_ENABLED": "false",
    }
    os.chdir(project / "tools/inspector")
    os.execvpe("npm", ["npm", "start", "--", "--web", "--config", str(path)], env)


if __name__ == "__main__":
    main()

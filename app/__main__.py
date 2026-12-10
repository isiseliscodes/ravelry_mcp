"""Application entrypoint and minimal manual API command."""

import argparse
import sys
from collections.abc import Sequence

from app.config import Settings, get_settings
from app.ravelry.account import RavelryAccountService
from app.ravelry.client import HttpRavelryClient
from app.ravelry.errors import RavelryError


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ravelry connector")
    parser.add_argument("command", nargs="?", choices=("whoami", "mcp"))
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if args.command == "whoami":
        return _run_whoami(settings)
    if args.command == "mcp":
        return _run_mcp(settings)
    print(f"Settings loaded for user {settings.ravelry_username}")
    return 0


def _run_whoami(settings: Settings) -> int:
    """Execute the whoami use case and translate expected errors for the CLI."""
    try:
        with HttpRavelryClient(
            settings.ravelry_access_key, settings.ravelry_personal_key
        ) as client:
            username = RavelryAccountService(client).verify_configured_username(
                settings.ravelry_username
            )
    except RavelryError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(username)
    return 0


def _run_mcp(settings: Settings) -> int:
    """Start the MCP server over stdio."""
    from app.mcp import create_mcp_server

    create_mcp_server(settings).run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

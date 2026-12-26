"""Application entrypoint and minimal manual API command."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from app.config import Settings, get_settings
from app.handspun.errors import HandspunError
from app.ravelry.account import RavelryAccountService
from app.ravelry.client import HttpRavelryClient
from app.ravelry.errors import RavelryError


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ravelry connector")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("whoami", help="check the credentials")
    commands.add_parser("mcp", help="run the MCP server over stdio")
    importer = commands.add_parser(
        "import-handspun", help="import handspun projects from a CSV file"
    )
    importer.add_argument("file", type=Path)
    importer.add_argument(
        "--dry-run", action="store_true", help="only check the file, save nothing"
    )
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
    if args.command == "import-handspun":
        return _run_import(settings, args.file, dry_run=args.dry_run)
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


def _run_import(settings: Settings, path: Path, *, dry_run: bool) -> int:
    """Import handspun projects from a CSV file and report what happened."""
    from app.handspun.cli import open_importer

    try:
        with open_importer(settings) as importer:
            result = importer.run(settings.ravelry_username, path, dry_run=dry_run)
    except (HandspunError, RavelryError) as exc:
        print(f"Nothing was imported. {exc}", file=sys.stderr)
        return 1
    if result.errors:
        print("Nothing was imported. Correct these rows:", file=sys.stderr)
        print(*result.errors, sep="\n", file=sys.stderr)
        return 1
    verb = "Would import" if dry_run else "Imported"
    print(f"{verb} {len(result.new)} project(s).")
    if result.skipped:
        print(f"Skipped {len(result.skipped)} already imported.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

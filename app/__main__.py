"""Application entrypoint and minimal manual API command."""

import argparse

from app.config import get_settings
from app.ravelry import RavelryClient


def main() -> None:
    parser = argparse.ArgumentParser(description="Ravelry connector")
    parser.add_argument("command", nargs="?", choices=("whoami",))
    args = parser.parse_args()
    settings = get_settings()
    if args.command == "whoami":
        with RavelryClient(
            settings.ravelry_access_key, settings.ravelry_personal_key
        ) as client:
            user = client.get_current_user().get("user", {})
        username = user.get("username") or ""
        if not username:
            raise RuntimeError("Ravelry response did not include user.username")
        if username != settings.ravelry_username:
            raise RuntimeError(
                "Ravelry authenticated a different account than RAVELRY_USERNAME: "
                f"API returned {username!r}, configured value is "
                f"{settings.ravelry_username!r}. Check the credentials in .env."
            )
        print(username)
        return
    print(f"Settings loaded for user {settings.ravelry_username}")


if __name__ == "__main__":
    main()

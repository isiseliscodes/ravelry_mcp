"""Minimal entrypoint: load settings and confirm the process can start."""

from app.config import get_settings


def main() -> None:
    settings = get_settings()
    print(f"Settings loaded for user {settings.ravelry_username}")


if __name__ == "__main__":
    main()

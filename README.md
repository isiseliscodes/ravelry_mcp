# Ravelry MCP connector

[![CI](https://github.com/isiseliscodes/ravelry_mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/isiseliscodes/ravelry_mcp/actions/workflows/ci.yml)

Local MCP connector for the Ravelry account `[username]` (projects, yarn stash, fiber stash), plus a handspun projects add-on. Personal use only. Not made by or endorsed by Ravelry.

Context: [`docs/context.md`](docs/context.md). PR plan: [`docs/pr-plan.md`](docs/pr-plan.md).

## Current status (PR 2)

PR 2 adds an authenticated Ravelry base client, typed API errors, bounded retries for reads on HTTP 503, pagination and a `whoami` command that checks the configured account. No MCP server yet.

## Requirements

- Docker and Docker Compose
- Ravelry personal API credentials (Access Key + Personal Key)

## Setup

```bash
cp .env.example .env
# Edit .env and set RAVELRY_ACCESS_KEY, RAVELRY_PERSONAL_KEY, RAVELRY_USERNAME
docker compose build
```

## Run

Loads settings and prints the configured username (fails clearly if env vars are missing):

```bash
docker compose run --rm app
```

Check the credentials against Ravelry and print the authenticated username:

```bash
docker compose run --rm app python -m app whoami
```

## Lint and test

All linting and tests run inside Docker:

```bash
docker compose run --rm app ruff check .
docker compose run --rm app ruff format --check .
docker compose run --rm app pytest
```

## Layout

```
app/               Application package and CLI
app/config/        Settings (pydantic-settings)
app/ravelry/       Ravelry client, account service, interfaces and errors
tests/             Unit tests
docs/              Context, PR plan and manual test guides
```

## Stack (approved)

| Area | Choice |
|---|---|
| Python | 3.13 |
| Dependencies | plain pip (`requirements.txt`, `requirements-dev.txt`) |
| Settings | pydantic-settings |
| Runtime | Docker |

## License

MIT. See [LICENSE](LICENSE).

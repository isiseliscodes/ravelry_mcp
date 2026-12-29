# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Local MCP server for one configured Ravelry account (projects, patterns, queue, yarn and fiber stash, photos), plus a local HTTP API and database for handspun projects, which Ravelry's API does not expose.

Read these when the task touches them:

- `.cursor/rules/engineering.mdc`: the full engineering rules. Section 8 is outdated, see [Workflow](#workflow).
- `docs/context.md`: how the Ravelry API really behaves, checked against the live API. Read it before adding or changing a Ravelry call, and record new findings there.
- `docs/pr-plan.md`: scope of each PR, and what is deliberately excluded.
- `README.md`: every tool, field and environment variable.

## Commands

Everything runs in Docker (Python 3.13), as in CI:

```bash
docker compose build                                  # only after changing requirements or the Dockerfile
docker compose run --rm app ruff check .
docker compose run --rm app ruff format --check .     # drop --check to format
docker compose run --rm app pytest
docker compose run --rm app pytest tests/test_mcp_queue.py::test_list_queue_returns_a_page

docker compose run --rm app python -m app whoami      # checks .env against the real Ravelry
docker compose up -d handspun-api                     # applies migrations, serves http://localhost:8000
```

Without a Docker daemon, the checks also pass in a Python 3.13 virtualenv with `requirements-dev.txt`. The tests need no `.env` and no network.

The containers mount this folder, so code changes only need a restart of the MCP client and of `handspun-api`. `docker compose down -v` deletes the handspun database.

## Architecture

Two processes share one image: the MCP server over stdio (`python -m app mcp`), started by the MCP client, and the long-running handspun API (FastAPI on SQLite).

**Ravelry tools:** `app/mcp/tools/*` → services in `app/ravelry/*` → `RavelryClient` protocol (`protocols.py`) → `HttpRavelryClient` (`client.py`).

- Each tool is a `create_<tool>_handler(settings, client_factory, ...)` that returns the function MCP exposes. The inner function's name, signature and docstring are what the model sees. Register it in `app/mcp/server.py` with accurate read-only, destructive and idempotent hints.
- Handlers only build the services, wrap the result in `ToolSuccess[...]` (`app/mcp/schemas.py`) and turn `RavelryError` or `HandspunError` into a stable error code with `to_tool_error` (`app/mcp/errors.py`). Validation and rules belong in the services.
- Reads and writes are separate services (`stash.py` / `stash_writes.py`), with input validation in `*_input.py` where it is shared or long.

**Handspun tools:** `app/mcp/tools/handspun.py` → `HandspunWorkflow` (`workflow.py`) → `HttpHandspunClient` → HTTP → `app/handspun/api` → `HandspunService` → repository → SQLite.

- MCP tools must go through the HTTP API, never call `HandspunService` directly. The API mirrors Ravelry's routes, `data` payload and JSON, so that it could be replaced by official endpoints. The CSV import command (`app/handspun/cli.py`) is the exception and uses the service directly.
- `HandspunWorkflow` is where the handspun API and Ravelry meet. `finish_handspun` must stay safe to repeat: it takes a file lock and tags the yarn entry, so that a retry finds it instead of creating a second one.
- The schema changes only through Alembic migrations in `app/handspun/migrations/versions`. A test checks that the models and migrations match.

## Behaviour to preserve

- **Ravelry accepts bad values and reports success.** Writes validate the input first, then compare the saved object with the request (`submit_data` and `reject_mismatches` in `writes.py`).
- **POSTs are never retried.** Only GETs are, and only on 503. A POST without an answer raises `RavelryUnconfirmedRequest`, because it may have been saved.
- **Check ownership on the response** with `require_owned_item`: Ravelry ignores the username in project URLs and serves any public project by ID. Queue entries have no username, so they are checked against the account's own list.
- **Both HTTP clients turn JSON `null` into `""`.** Test optional response fields for emptiness, not for `None`.
- **Never call a Ravelry `DELETE` endpoint** unless explicitly asked. "Remove from the queue" means moving the entry to the end.
- **"Today" uses `RAVELRY_TIMEZONE`** and an injected `clock`; store times in UTC.

## Tests

Tests never reach Ravelry. Tool tests call `create_mcp_server` with fakes injected through `ravelry_client_factory` or `handspun_client_factory`, using an in-memory MCP client. `tests/test_mcp_handspun.py` runs the real API and database and fakes only Ravelry. Database tests use the `handspun_engine` fixture, which applies the real migrations.

## Workflow

- The repository is public. Never commit real usernames, Ravelry data or exports, not even in fixtures or docs. `data/` is ignored by Git and holds local files.
- Ask before adding a dependency or changing the schema or existing behaviour.
- Before every commit, review the diff and run Ruff and the tests. Claude commits, and merges the PR once CI passes. This replaces "Never commit or push" in section 8 of the engineering rules and the same rule in `docs/pr-plan.md`.
- A feature PR also updates the README and `docs/pr-plan.md`, and adds a manual test guide as `docs/testing/pr-XX.md`. `XX` is the number in the plan, not the GitHub number.

# PR plan: Ravelry MCP connector + handspun add-on

Final result: a local MCP server (in Docker) that updates projects, yarn stash and fiber stash on Ravelry, plus a local handspun projects API linked to Ravelry.

Context and API facts: `docs/context.md`. Rules: `.cursor/rules/engineering.mdc`.

## Slicing criteria

- Each PR serves a single purpose and works on its own: it can be merged, run and tested without waiting for the next one.
- No PR includes code from another stage. If a PR needs something from a future stage, solve it with a minimal interface or reorder the plan; never pull work forward.
- No PR uses Ravelry `DELETE` endpoints.
- The MVP (PRs 1 to 11) is text only. Photos start in PR 16.
- Every PR ends with a manual test guide in `docs/testing/pr-XX.md`. Isis runs it locally before committing; the agent never commits.
- Every PR includes unit tests, passes `ruff check`, `ruff format` and `pytest` inside Docker, and updates the README with what it adds.
- CI (Ruff + pytest in Docker) must pass on every PR before merge.

## Stack (approved)

| Area | Choice | Why |
|---|---|---|
| Python | 3.13 | Stable, broad library support |
| Dependencies | plain pip, pinned `requirements.txt` + `requirements-dev.txt` | Simple, no extra tooling |
| Settings | pydantic-settings | Validates env vars at startup |
| HTTP client | httpx (tests with respx) | Sync and async, easy to mock |
| MCP | official `mcp` Python SDK, stdio transport | Standard for local clients (Cursor, Claude Code, Claude desktop app) |
| Photos | Pillow, pillow-heif | Removes the location and other metadata; pillow-heif reads HEIC |
| Local DB | SQLite + SQLAlchemy 2.0 + Alembic | Single local user; reversible migrations |
| Local API | FastAPI | Pydantic-based, auto-generated OpenAPI (the spec for Ravelry) |
| Handspun MCP tools | call the local API over HTTP, not the service layer | MCP uses the API exactly as it would use Ravelry's, so the base-URL swap really works |
| Import format | CSV | Easy to fill in a spreadsheet |

## Dependency map

```
1 → 2 → 3 → 4 → 5
          ├→ 6
          └→ 7
1 → 8 → 9
3 + 6 + 7 + 9 → 10
10 → 11
```

PRs 4, 6 and 7 are independent of each other. The add-on branch (8 and 9) can be done in parallel with the Ravelry branch (2 to 7).

---

## PR 1: Project foundation

**Goal:** an empty but runnable repo, from scratch.

**Includes:**
- Folder structure (`app/`, `app/config/`, `tests/`, `docs/`).
- `Dockerfile` (pinned base image, non-root user) and `docker-compose.yml`.
- Python 3.13 base image, pinned `requirements.txt` and `requirements-dev.txt` (plain pip).
- Ruff and pytest configuration.
- Settings loaded from environment variables with pydantic-settings in `app/config/settings.py`, validated at startup (fails clearly if `RAVELRY_ACCESS_KEY`, `RAVELRY_PERSONAL_KEY` or `RAVELRY_USERNAME` are missing).
- `.env.example`, `.gitignore`, `.dockerignore`.
- README with how to run and test.
- GitHub Actions CI workflow (Ruff + pytest in Docker).
- MIT `LICENSE`.

**Excludes:** any Ravelry call and any MCP code.

**Done when:** `docker compose run` runs Ruff and pytest green, with tests for settings loading.

## PR 2: Ravelry base client

**Goal:** talk to the Ravelry API safely and testably.

**Includes:**
- Client interface (abstraction) and its httpx implementation with Basic Auth.
- Explicit handling of 400, 403, 404, 405 and 503 errors, with custom exceptions.
- Retries for reads only, on 503.
- Pagination helper (`page`, `page_size`).
- Null/missing value normalization.
- First real endpoint: `GET /current_user.json`.
- A minimal command for manual testing (e.g. `whoami`).

**Excludes:** project, stash or fiber endpoints, and MCP.

**Done when:** tests with respx-mocked HTTP cover auth, errors, retries and pagination, and the manual command returns the real username.

## PR 3: MCP server foundation

**Goal:** an MCP server that Cursor, Claude Code or the Claude desktop app can connect to.

**Includes:**
- MCP server with the official `mcp` Python SDK over stdio, running in Docker.
- Tool registration with input validation.
- A single tool: `whoami`, using the PR 2 client.
- Common response and error format for tools.
- README instructions to connect it to each client.

**Excludes:** project, stash, fiber or handspun tools.

**Done when:** the server shows as connected in the client and `whoami` returns real data.

## PR 4: Knitting projects, read

**Goal:** query projects from MCP.

**Includes:**
- Client: `GET /projects/{username}/list.json` and `GET /projects/{username}/{id}.json`.
- Reference data `crafts` and `project_statuses`, cached with a TTL.
- MCP tools: `list_projects` (paginated) and `get_project`.

**Excludes:** creating or updating projects.

**Done when:** the real projects for the configured Ravelry account are listed from the MCP client and one project's detail is shown.

## PR 5: Knitting projects, write

**Goal:** update Ravelry from MCP.

**Includes:**
- Client: `POST /projects/{username}/create.json` and `POST /projects/{username}/{id}.json`.
- Craft and status validation against the PR 4 reference data.
- MCP tools: `create_project` and `update_project` (progress, status, dates, notes).
- Timezone-aware dates, with DST and leap-year tests.

**Excludes:** deletion.

**Done when:** a test project's progress is updated from MCP and the change shows on ravelry.com.

## PR 6: Yarn stash

**Goal:** manage skeins from MCP.

**Includes:**
- Client: list, get, create and update on `/people/{username}/stash/...`.
- MCP tools: `list_stash` (filterable by `handspun`), `get_stash`, `create_stash` and `update_stash`.
- Check whether the summary list includes the `handspun` field or each entry must be fetched (open item in `docs/context.md`).

**Excludes:** deletion and anything related to fiber.

**Done when:** a test entry with `handspun: true` is created and updated from MCP.

## PR 7: Fiber stash

**Goal:** manage fiber from MCP.

**Includes:**
- Client: get, create and update on `/people/{username}/fiber/...`, and reading `/people/{username}/stash/unified/list.json` to list fiber.
- Fiber reference data (attributes, categories and groups), cached.
- MCP tools: `list_fiber`, `get_fiber`, `create_fiber` and `update_fiber`.

**Excludes:** deletion and the handspun link.

**Done when:** the real fiber is listed and a test entry is updated from MCP.

## PR 8: Handspun, domain and persistence

**Goal:** the handspun project model, stored locally.

**Includes:**
- Handspun project entity with Ravelry-style field names: name, status, progress, start and finish dates, notes, grist, WPI, twist direction, plies, tools, skein names.
- Optional link fields: source fiber ID and resulting yarn stash entry ID. IDs only; the actual linking is PR 10.
- SQLite database in a Docker volume, SQLAlchemy 2.0 models, reversible Alembic migrations and database-level constraints.
- Repository (abstraction) and service layer with business rules (valid statuses, progress 0 to 100, date consistency).
- Timezone-aware dates, with DST and leap-year tests.

**Excludes:** HTTP API, MCP and Ravelry calls.

**Done when:** service and repository tests cover creation, updates, validations and migrations up and down.

## PR 9: Handspun, local API

**Goal:** the handspun projects API running locally, shaped as a spec Ravelry could adopt.

**Includes:**
- FastAPI service in `docker compose`.
- Ravelry-style routes:
  - `GET /people/{username}/handspun/list.json`
  - `GET /people/{username}/handspun/{id}.json`
  - `POST /people/{username}/handspun/create.json`
  - `POST /people/{username}/handspun/{id}.json`
- `data` payload on create and update; responses and errors shaped like the Ravelry API.
- Pagination matching Ravelry's.
- OpenAPI documentation generated by FastAPI, reusable later for the proposal.

**Excludes:** deletion, MCP and Ravelry calls.

**Done when:** a local handspun project can be created, listed, read and updated with curl, with tests for every route.

## PR 10: Handspun, Ravelry integration and MCP

**Goal:** the full fiber → handspun → skein flow, usable from MCP.

**Includes:**
- On handspun project creation, validate that the source fiber exists on Ravelry (PR 7 client).
- On finish, create the skein in the yarn stash with `handspun: true` (PR 6 client) and store its ID. The operation must be idempotent: a retry never duplicates skeins.
- An HTTP client for the local handspun API, used by the MCP tools (they never call the service layer directly).
- MCP tools: `list_handspun`, `get_handspun`, `create_handspun`, `update_handspun_progress` and `finish_handspun`.

**Excludes:** importing existing projects.

**Done when:** from MCP, a handspun project is created from a real fiber entry, its progress updated, it is finished, and the skein shows in the yarn stash on ravelry.com.

## PR 11: Import existing handspun projects

**Goal:** load the 21 handspun projects already on Ravelry, which the API does not expose.

**Includes:**
- CSV import template, filled in by hand from the website.
- Idempotent import command, with validation and per-row error reporting.
- Optional linking to existing fiber and skeins by ID.

**Excludes:** scraping the Ravelry website (excluded by the license agreement).

**Done when:** a test template with invented data imports correctly, and then the real data is loaded into the local database. Real data is never committed.

## PR 12: Projects page and synchronized mark

**Goal:** see all handspun projects in a browser, and know which ones match Ravelry.

**Includes:**
- A read-only page at `/`, served by the handspun API.
- A `synchronized` field: false on new projects, set to true once Ravelry was checked, and back to false when the project's data changes.

**Excludes:** copying data to or from ravelry.com, and editing from the page.

**Done when:** the page shows every project with its mark, and existing projects survive the migration.

## PR 13: Ravelry ID of handspun projects

**Goal:** a local project stays linked to its page on Ravelry when it is renamed there.

**Includes:**
- A `ravelry_id` field, set with `update_handspun_progress`. The ID comes from `spinning_project_id` in the fiber stash entry.
- A link to the project's page on Ravelry from the page of PR 12.

**Excludes:** reading or writing handspun projects on ravelry.com.

**Done when:** the link of a project opens its page on Ravelry, also after a rename there.

## PR 14: Link projects to patterns

**Goal:** link a project to its pattern on Ravelry without opening a browser.

**Includes:**
- A read-only `search_patterns` tool.
- A `pattern_id` field in `create_project` and `update_project`, checked before writing and compared with the saved project.

**Excludes:** unlinking a pattern, patterns that are not on Ravelry, and needle sizes.

**Done when:** a project created from MCP shows its pattern on ravelry.com.

## PR 15: Pattern queue

**Goal:** manage the Ravelry queue from MCP.

**Includes:**
- MCP tools: `list_queue`, `add_to_queue`, `move_in_queue` and `update_queue_entry` (notes, who it is for, dates).
- A pattern that is already in the queue is not added again.
- Asking to delete a pattern from the queue moves it to the end.

**Excludes:** removing entries, tags, and linking stash yarn to an entry.

**Done when:** a pattern is added, moved to the top and back to the end from MCP, and the others keep their order on ravelry.com.

## PR 16: Project photos

**Goal:** add a photo to a knitting project without opening a browser.

**Includes:**
- An `add_project_photo` tool that uploads a JPG, PNG or HEIC file from `data/photos`.
- Removal of the GPS location and all other metadata before uploading.

**Excludes:** stash, fiber and handspun photos, and deleting, reordering or captioning photos.

**Done when:** a photo added from MCP shows in the project on ravelry.com.

---

## Out of the MVP

- Photos of the yarn and fiber stash: planned as separate PRs after PR 16. Photos of handspun projects are excluded, because the API has no route for them.
- Deleting projects, stash and fiber.
- OAuth 2.0 for other users.
- The email and proposal to Ravelry.

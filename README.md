# Ravelry MCP connector

[![CI](https://github.com/isiseliscodes/ravelry_mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/isiseliscodes/ravelry_mcp/actions/workflows/ci.yml)

Local MCP connector for the Ravelry account `[username]` (projects, yarn stash, fiber stash), plus a handspun projects add-on. Personal use only. Not made by or endorsed by Ravelry.

Context: [`docs/context.md`](docs/context.md). PR plan: [`docs/pr-plan.md`](docs/pr-plan.md).

## Current status (PR 16)

PR 2 adds the authenticated Ravelry base client. PR 3 adds the MCP server and `whoami`. PR 4 adds read-only project listing and detail tools. PR 5 adds `create_project` and `update_project`. PR 6 adds the yarn stash tools: `list_stash`, `get_stash`, `create_stash` and `update_stash`. PR 7 adds the fiber stash tools: `list_fiber`, `get_fiber`, `create_fiber` and `update_fiber`. PR 8 adds the local database and business rules for handspun projects, and PR 9 the local HTTP API for them. PR 10 adds their MCP tools: `list_handspun`, `get_handspun`, `create_handspun`, `update_handspun_progress` and `finish_handspun`. PR 11 adds the import of existing handspun projects from a CSV file. PR 12 adds a page that shows the handspun projects and a mark for the ones synchronized with Ravelry. PR 13 stores the ID of each handspun project on Ravelry. PR 14 adds `search_patterns` and links projects to patterns. PR 15 adds the pattern queue tools: `list_queue`, `add_to_queue`, `move_in_queue` and `update_queue_entry`. PR 16 adds `add_project_photo`.

## Requirements

- Docker and Docker Compose
- Ravelry personal API credentials (Access Key + Personal Key)

## Setup

```bash
cp .env.example .env
# Edit .env and set RAVELRY_ACCESS_KEY, RAVELRY_PERSONAL_KEY, RAVELRY_USERNAME
docker compose build
```

Optionally set `RAVELRY_TIMEZONE` to an IANA timezone name such as `America/Argentina/Buenos_Aires` (default `UTC`). It decides what "today" means when a project is finished without a completion date. Ravelry does not expose an account timezone, so it cannot be read from the API. An invalid name stops the server at startup.

## How it runs

Everything runs in Docker, from one image built from this folder:

- **MCP server (`app`):** your MCP client starts it with `docker compose run` when it connects and removes the container when it disconnects. It talks to the client over standard input/output and to Ravelry over HTTPS.
- **Handspun API (`handspun-api`):** a local HTTP server for handspun projects that keeps running, also after Docker restarts, until you stop it. The handspun tools of the MCP server need it. Only this computer can reach it.
- **Database:** a SQLite file in the Docker volume `handspun_data`. It survives container removal and rebuilds.

The containers use the code in this folder directly. To update, run `git pull` and restart the MCP client and the API. If `requirements.txt` or the `Dockerfile` changed, run `docker compose build` first.

## Run

Loads settings and prints the configured username (fails clearly if env vars are missing):

```bash
docker compose run --rm app
```

Check the credentials against Ravelry and print the authenticated username:

```bash
docker compose run --rm app python -m app whoami
```

The MCP server waits for a client on standard input/output. Build the image once, then connect from a supported MCP client using the setup below.

### Cursor

Add this entry to `.cursor/mcp.json` (create the file if needed). Replace the compose file path with its absolute path on your machine:

```json
{
  "mcpServers": {
    "ravelry": {
      "command": "docker",
      "args": [
        "compose",
        "--progress",
        "quiet",
        "-f",
        "/absolute/path/to/ravelry/docker-compose.yml",
        "run",
        "--rm",
        "-i",
        "-T",
        "app",
        "python",
        "-m",
        "app",
        "mcp"
      ]
    }
  }
}
```

Restart Cursor or reload MCP servers. The server should appear as connected and provide the `whoami` tool. See the [Cursor MCP guide](https://cursor.com/docs/mcp).

### Claude Code

Register a user-scoped stdio server from a terminal. Replace the compose file path with its absolute path:

```bash
claude mcp add --scope user --transport stdio ravelry -- \
  docker compose --progress quiet -f /absolute/path/to/ravelry/docker-compose.yml \
  run --rm -i -T app python -m app mcp
```

Check the connection with `claude mcp list` or `/mcp` inside Claude Code. See the [Claude Code MCP guide](https://code.claude.com/docs/en/mcp).

### Claude Desktop

Add the same `mcpServers` JSON entry shown for Cursor to `claude_desktop_config.json`:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Linux: `~/.config/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

Restart Claude Desktop after saving. Open its developer or MCP settings to confirm the server is connected. See the [MCP local server guide](https://modelcontextprotocol.io/docs/develop/connect-local-servers).

### Tool response

`whoami` takes no arguments. A successful result has this shape:

```json
{
  "status": "success",
  "data": { "username": "your_ravelry_username" }
}
```

Failures use the MCP tool error flag and a stable category such as `authentication_failed`, `access_denied`, `not_found`, `invalid_response`, `account_mismatch`, or `service_unavailable`.

### Project tools

`list_projects` returns one page at a time. It accepts optional `page` (default `1`) and `page_size` (default `20`, maximum `100`). `total` and `page_count` come from Ravelry's paginator and are `null` if it omits them; stop after `page_count` pages, or when `projects` is empty. The result includes the requested page, page size, those totals, and project objects:

```json
{
  "status": "success",
  "data": {
    "page": 1,
    "page_size": 20,
    "total": 88,
    "page_count": 5,
    "projects": [{ "id": 123, "name": "Sample project" }]
  }
}
```

Pass an ID from that result to `get_project` as `project_id` to retrieve its full project object. Both tools are read-only. `get_project` only returns projects owned by the configured account: Ravelry serves any public project by ID, so other accounts' projects are reported as `not_found`.

### Writing projects

`create_project` and `update_project` change the configured account. They never delete anything.

| Field | Notes |
|---|---|
| `name` | Required to create; optional to rename. |
| `craft`, `status` | A name (`"Knitting"`, `"In progress"`) or a numeric ID, checked against Ravelry's own lists. Craft defaults to Knitting when creating. |
| `progress` | Whole number from 0 to 100. Use `0` to restart a project. |
| `started`, `completed` | A real calendar date, `YYYY-MM-DD` or `YYYY/MM/DD`. |
| `notes` | Free text. |
| `pattern_id` | Links a pattern from Ravelry's database, replacing any other. It must exist there; find it with `search_patterns`. |
| `clear_fields` | `update_project` only: any of `started`, `completed`, `notes`. Status, craft, name, progress and the pattern cannot be cleared. |

Fields you leave out stay unchanged. Setting the status to Finished without a completed date fills in today's date in `RAVELRY_TIMEZONE`, unless the project already has one or you clear it in the same call. `update_project` first checks that the project belongs to the configured account.

Ravelry itself validates almost nothing. An unknown craft or status ID blanks the field, progress above 100 is stored as 127, and `2026-02-30` is stored as 28 February, all while reporting success. So every value is checked before it is sent, and the saved result is compared with what was requested. A mismatch is reported as `write_mismatch`. Bad input is reported as `validation_failed` with the valid options.

`create_project` is not idempotent: calling it twice creates two projects. Errors are never retried automatically for writes.

### Project photos

`add_project_photo` uploads a photo from your computer and adds it to a knitting project. Put the photo in the folder `data/photos` (create it once with `mkdir -p data/photos`; Git ignores `data/`), then pass its name as `filename` and the project's `project_id`. The server can read photos only from that folder, not from the rest of your computer. Set `RAVELRY_PHOTOS_DIR` in `.env` to use another folder that the container can see.

- **Formats:** JPG, PNG and HEIC, up to 49 MB, detected from the content. HEIC is converted to JPG.
- **Privacy:** the GPS location and all other metadata are removed from the uploaded copy, which also gets a neutral file name. The photo is turned upright first. Your original file does not change.
- **Result:** Ravelry processes photos for a few seconds, so the tool waits until the new one shows in the project. If `confirmed` is `false`, Ravelry accepted the photo but does not show it yet: check with `get_project` before trying again.
- **Limits:** calling it twice adds the photo twice. Photos can only be deleted on ravelry.com.

### Patterns

`search_patterns` searches all of Ravelry's patterns by text (`query`), for example a name and its designer. It returns one page (`page`, and `page_size`, default `10`, maximum `100`) with the results under `patterns`. The `id` of a result is the `pattern_id` for `create_project` and `update_project`. Names repeat, so check the designer (`pattern_author`) or the `permalink`, the last part of the pattern's address on ravelry.com. It is read-only.

### Pattern queue

`list_queue` returns one page (`page`, `page_size` as in `list_projects`) with the entries under `queued_projects`, ordered by `position_in_queue`, which starts at 1. The `id` of an entry is its `queue_id` in the other tools.

| Tool | What it does |
|---|---|
| `add_to_queue` | Adds a pattern by `pattern_id`, at `position` or at the end. A pattern that is already in the queue is rejected. |
| `move_in_queue` | Moves an entry to `position`, or to the end without one. The others keep their order. |
| `update_queue_entry` | Changes the details of an entry. `clear_fields` empties any of them. |

The details are `notes`, `make_for` (who it is for, up to 128 characters), `start_on` and `finish_by` (dates).

No tool removes an entry. When you ask to delete a pattern from the queue, it is moved to the end and stays there until you remove it on ravelry.com. After each change the entry is read again and compared with the request (`write_mismatch`).

### Yarn stash

`list_stash` returns one page (`page`, `page_size` as in `list_projects`) with the entries under `stash`. Set `handspun` to `true` or `false` to filter. Ravelry cannot filter by that field, so a filtered call reads the whole stash, one request per 100 entries, and `total` and `page_count` then count only the matches. `get_stash` returns one entry of the configured account by `stash_id`.

`create_stash` and `update_stash` take these fields:

| Field | Notes |
|---|---|
| `name` or `yarn_id` | One of them is required to create, never both. `yarn_id` links a yarn from Ravelry's database, which then provides the name. |
| `handspun` | `true` for handspun yarn. Defaults to `false` when creating. |
| `status` | `In stash` (1), `All used up` (2), `Will trade or sell` (3), `Traded/sold/gifted` (4) or, for handspun only, `In progress` (5). Name or ID. |
| `colorway`, `dye_lot`, `location`, `notes` | Free text. |
| `tags` | A list. Tags cannot contain spaces or commas. An update replaces the whole list. |
| `skeins` | Number of skeins. |
| `yards_per_skein` or `meters_per_skein` | Length of one skein. |
| `grams_per_skein` or `ounces_per_skein` | Weight of one skein. |
| `clear_fields` | `update_stash` only: any of `colorway`, `dye_lot`, `location`, `notes`, `tags`. |

Fields you leave out stay unchanged. Renaming an entry also changes its address on ravelry.com. As with projects, input is checked before it is sent, the saved entry is compared with the request (`write_mismatch`), nothing is ever deleted, and `create_stash` is not idempotent.

### Fiber stash

`list_fiber` returns one page with the entries under `fiber_stash`. Ravelry only lists fiber mixed with yarn, so each call reads the combined list, one request per 100 entries. `get_fiber` returns one entry of the configured account by `fiber_id`. Ravelry returns fiber notes only as HTML, in `notes_html`.

`create_fiber` and `update_fiber` take these fields:

| Field | Notes |
|---|---|
| `name` | Required to create. |
| `fiber_company_name`, `colorway`, `location`, `notes` | Free text. |
| `status` | `In stash` (1), `All used up` (2), `Will trade or sell` (3), `Traded/sold/gifted` (4) or `In progress` (5). Name or ID. |
| `clear_fields` | `update_fiber` only: any of `fiber_company_name`, `colorway`, `location`, `notes`. |

The weight and the fiber content of an entry can only be set on ravelry.com: the API documents no field for them. Changing the name or the company also changes the entry's address on ravelry.com. The other rules are the same as for the yarn stash.

## Handspun projects

Ravelry's API does not expose handspun projects, so this add-on keeps them in a local SQLite database and serves them through a local HTTP API shaped like Ravelry's. Start it with:

```bash
docker compose up -d handspun-api
```

This also creates or updates the database. Open `http://localhost:8000` in a browser to see all your handspun projects; the page is read-only. The API listens on the same address; set `HANDSPUN_API_PORT` in `.env` to use another port. Interactive documentation is at `/docs`, and the OpenAPI specification at `/openapi.json`. Stop it with `docker compose stop handspun-api`.

`docker compose down -v` deletes the volume and every handspun project in it. Set `HANDSPUN_DATABASE_URL` to use another SQLite file.

A project belongs to a Ravelry username and has these fields:

| Field | Notes |
|---|---|
| `name` | Required, up to 255 characters. |
| `project_status_id` | Ravelry's project statuses: 1 In progress (default), 2 Finished, 3 Hibernating, 4 Frogged. |
| `progress` | Whole number from 0 to 100. |
| `started`, `completed` | Dates. Finishing a project without a completed date fills in today's date in `RAVELRY_TIMEZONE`. |
| `notes` | Free text. |
| `grist` | Yards per pound. |
| `wpi` | Wraps per inch, a whole number. |
| `twist_direction` | `S` or `Z`. |
| `plies` | Number of plies. |
| `tools`, `skein_names` | Lists of text. |
| `fiber_stash_id`, `stash_id` | IDs of the source fiber and the resulting yarn on Ravelry. |
| `permalink` | Last part of the project's address on ravelry.com. Read-only, and only set for imported projects. |
| `ravelry_id` | ID of the handspun project on Ravelry. Its page, `ravelry.com/people/{username}/handspun/{ravelry_id}`, keeps working when the project is renamed there, unlike the address with the name. Two projects cannot have the same one. |
| `synchronized` | Whether ravelry.com has the same data. Starts as `false`. Set it to `true` without other changes, except `ravelry_id`, after checking the project there. Any later change to the project's data, or to a `ravelry_id` that was already set, sets it back to `false`. It cannot notice changes made on ravelry.com. |

### Handspun tools

The API must be running. If it is not, the tools answer `service_unavailable` with the command that starts it. The tools use the field names above, except for `status`, which takes a name or an ID, and `clear_fields`, which lists the fields to empty.

| Tool | What it does |
|---|---|
| `list_handspun` | One page of projects, newest first (`page`, `page_size`). |
| `get_handspun` | One project by `project_id`. |
| `create_handspun` | Starts a project. `fiber_stash_id` is optional and must exist in the fiber stash on Ravelry. Calling it twice creates two projects. |
| `update_handspun_progress` | Changes the given fields. `fiber_stash_id` and `stash_id` must exist on Ravelry. It cannot set the status to Finished. |
| `finish_handspun` | Finishes the project and adds its yarn to the Ravelry yarn stash with `handspun: true`. |

`finish_handspun` takes `completed` and the details of the yarn: `yarn_name` (default: the project name), `colorway`, `location`, `notes`, `tags`, `skeins`, and the length and weight of one skein, as in `create_stash`. It stores the ID of the new entry in the project.

It is safe to repeat. The entry gets a tag such as `handspun-3-20261215120000`, which identifies the project, so a retry after an error finds the entry instead of adding a second one. Keep that tag until the project shows a `stash_id`. An entry that already exists is not changed; use `update_stash` for that.

Ravelry's API does not list handspun projects, but it does show their IDs: once a project on ravelry.com uses a fiber from the stash, `get_fiber` returns its ID as `spinning_project_id` in `fiber_packs`. Save it as `ravelry_id` and the page at `http://localhost:8000` links the project to Ravelry.

### Importing existing projects

Ravelry's API does not expose the handspun projects already on the website, so they are copied by hand into a CSV file and imported. Copy the template into `data/`, which Git ignores:

```bash
mkdir -p data
cp docs/handspun-import-template.csv data/handspun.csv
```

Open it in a spreadsheet, replace the sample rows with one row per project, and save it as CSV (UTF-8). Keep the header.

| Column | Notes |
|---|---|
| `permalink` | Required. The project's address on ravelry.com, or only its last part. It identifies the project. |
| `name` | Required. |
| `status` | `In progress` (default), `Finished`, `Hibernating` or `Frogged`. |
| `progress` | Default: 100 if the status is Finished, otherwise 0. |
| `started`, `completed` | `YYYY-MM-DD`. Format these columns as text so the spreadsheet does not rewrite the dates. A blank `completed` stays blank. |
| `grist` | Yards per pound, with a point for decimals. |
| `tools`, `skein_names` | Separate several with a vertical bar: `Wheel \| Niddy noddy`. |
| `fiber_stash_id`, `stash_id` | Optional IDs from `list_fiber` and `list_stash`. They must exist on Ravelry. |
| `notes`, `wpi`, `twist_direction`, `plies` | As in the table above. |

Check the file, then import it:

```bash
docker compose run --rm app python -m app import-handspun data/handspun.csv --dry-run
docker compose run --rm app python -m app import-handspun data/handspun.csv
```

If any row has an error, all errors are listed by row and nothing is imported. Repeating the import adds only the projects that are missing; it never changes or duplicates the ones already imported. Correct those with `update_handspun_progress`. If their yarn is already in your stash, link it with `stash_id` there before using `finish_handspun`, which otherwise adds a new entry. `list_handspun` shows the last row first.

### Handspun API

| Method | Route | Purpose |
|---|---|---|
| GET | `/` | Page with all projects, for a browser |
| GET | `/people/{username}/handspun/list.json` | List, newest first (`page`, `page_size`: default 50, maximum 100) |
| GET | `/people/{username}/handspun/{id}.json` | Detail |
| POST | `/people/{username}/handspun/create.json` | Create |
| POST | `/people/{username}/handspun/{id}.json` | Update |

`{username}` must be `RAVELRY_USERNAME`. There is no route to delete a project.

As in Ravelry's API, create and update take a JSON object in the `data` form field or as the request body. Fields you leave out stay unchanged, and `null` or an empty string clears an optional field:

```bash
curl -s "http://localhost:8000/people/$RAVELRY_USERNAME/handspun/create.json" \
  --data-urlencode 'data={"name": "Sample spin", "wpi": 14, "started": "2026/12/01"}'
```

Answers contain `handspun_project`, or `handspun_projects` and a `paginator`. Dates are written `YYYY/MM/DD`. Failed requests return 400, 403 or 404 with a list of messages in `errors`.

The API has no login. It is published only on this computer and rejects requests that come from other websites.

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
app/ravelry/       Ravelry client, account, project, yarn stash, fiber stash and photo services, input validation, interfaces and errors
app/handspun/      Handspun projects: HTTP API, rules, database models, repository and migrations
app/mcp/           MCP server, tool schemas, error mapping and tool handlers
tests/             Unit tests
docs/              Context, PR plan and manual test guides
```

## Stack (approved)

| Area | Choice |
|---|---|
| Python | 3.13 |
| Dependencies | plain pip (`requirements.txt`, `requirements-dev.txt`) |
| Settings | pydantic-settings |
| MCP | official Python SDK over stdio |
| Photos | Pillow, pillow-heif for HEIC |
| Local database | SQLite, SQLAlchemy 2.0, Alembic |
| Local API | FastAPI, served by uvicorn |
| Runtime | Docker |

## License

MIT. See [LICENSE](LICENSE).

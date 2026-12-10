# Ravelry MCP connector

[![CI](https://github.com/isiseliscodes/ravelry_mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/isiseliscodes/ravelry_mcp/actions/workflows/ci.yml)

Local MCP connector for the Ravelry account `[username]` (projects, yarn stash, fiber stash), plus a handspun projects add-on. Personal use only. Not made by or endorsed by Ravelry.

Context: [`docs/context.md`](docs/context.md). PR plan: [`docs/pr-plan.md`](docs/pr-plan.md).

## Current status (PR 3)

PR 2 adds the authenticated Ravelry base client. PR 3 adds an MCP server over stdio with one tool, `whoami`.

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

Failures use the MCP tool error flag and a stable category such as `authentication_failed`, `account_mismatch`, or `service_unavailable`.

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
| Runtime | Docker |

## License

MIT. See [LICENSE](LICENSE).

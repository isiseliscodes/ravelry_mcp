# Context: Ravelry connector + handspun projects add-on

Summary of the initial research (chat of 2026-12-08). Starting point for the design (`docs/design.md`) and the implementation.

## Goal

1. Build a local MCP connector for the configured Ravelry account, to update knitting projects and manage the stash.
2. Add a **handspun projects** add-on, because the Ravelry API does not expose them.
3. Once the MVP works, propose it to Ravelry's developers so they can adopt it officially, with the author as a collaborator.

## Decisions made

- **Scope:** personal, local use. Not distributed to the public, no commercial use.
- **Repo:** public on GitHub, as a portfolio project. Never commit personal data (real usernames, account names, credentials, real Ravelry data); use placeholders and env vars.
- **Add-on approach:** own service with a local database, linked by ID to the resources the API does expose (fiber and yarn stash). Rejected: scraping or automating the website (fragile, possible conflict with the Terms of Service) and waiting for Ravelry to build it.
- **Conventions:** the add-on mirrors the Ravelry API conventions (routes, `data` parameter, JSON shapes) so it works as a spec Ravelry could adopt.
- **Implementation model:** Sonnet.
- **Tests:** unit tests are mandatory.
- **Runtime:** Docker.
- **Photos:** the MVP was text only. Since PR 16, photos can be added to knitting projects; yarn and fiber stash are planned as separate PRs. Handspun photos are out: the API has no route for them.
- **Language:** all code, docs and rules are written in English.
- **Stack:** see the approved table in `docs/pr-plan.md` (Python 3.13, plain pip, pydantic-settings, httpx, official `mcp` SDK over stdio, SQLite + SQLAlchemy 2.0 + Alembic, FastAPI, CSV import).
- **Programming language:** Python (author's preference). Ravelry runs on Rails, so the hand-off to Ravelry is the API spec (routes, JSON shapes, OpenAPI), data model and tests, not the Python code. If Ravelry wants to adopt it, offer to port the handspun API to Ruby.
- **MCP portability:** the MCP server is language-independent for clients. Because the local handspun API mirrors Ravelry conventions, switching the MCP to official Ravelry endpoints should only require changing the base URL.
- **Security:** credentials in `.env` (listed in `.gitignore`). Never commit real account exports or databases with real data; tests use invented fixtures.

## Ravelry API: confirmed facts

Source: official documentation, https://www.ravelry.com/api (plain text version: https://ravelry.com/api.txt).

### Authentication

- Base URL: `https://api.ravelry.com`
- For use with your own account: **Basic Auth with a personal key**.
  - `ACCESS_KEY`: identifies the app, acts as the username.
  - `PERSONAL_KEY`: secret with full access to the account, acts as the password.
- Credentials are managed in the Pro account "My Apps" page: https://www.ravelry.com/pro/{pro-account}/apps
- Read-only credentials (public data only) and OAuth 2.0 (delegated, scoped access) also exist. Not needed for personal use.
- Account username: configured via `RAVELRY_USERNAME`. Available via `GET /current_user.json`, field `user.username`.

### Projects

| Method | Route | Purpose |
|---|---|---|
| GET | `/projects/{username}/list.json` | Project list |
| GET | `/projects/{username}/{id}.json` | Project detail |
| POST | `/projects/{username}/create.json` | Create project |
| POST | `/projects/{username}/{id}.json` | Update project |
| DELETE | `/projects/{username}/{id}.json` | Delete project (permanent) |
| POST | `/projects/{username}/{id}/create_photo.json` | Add photo |
| POST | `/projects/{username}/{id}/reorder_photos.json` | Reorder photos |
| GET | `/projects/{username}/{id}/comments.json` | Comments |
| POST | `/projects/crafts.json` | Valid crafts |
| POST | `/projects/project_statuses.json` | Valid statuses |
| GET | `/projects/search.json` | Search the project database |

### Photos

From a copy of the official documentation. Steps 1 to 3 were checked against the real API on 2026-12-27:

1. `POST /upload/request_token.json` returns a one-use `upload_token`.
2. `POST /upload/image.json` takes `upload_token` and the files `file0` to `file9` as multipart, up to 50 MB in total. It is not authenticated. The answer already has the image ID: `{"uploads": {"file0": {"image_id": 16}}}`.
3. `GET /upload/image/status.json` with `upload_token` returns the same, but calls the first file `file1`. The documentation shows a list in `uploads`; the API returns an object.
4. `POST /projects/{username}/{id}/create_photo.json` takes `image_id` (or `source_url`) and returns a `status_token` for `GET /photos/status.json`. Processing takes a few seconds.

`add_project_photo` does not use `/photos/status.json`: it reads the project until the new photo shows, which confirms the result itself.

### Patterns

| Method | Route | Purpose |
|---|---|---|
| GET | `/patterns/search.json` | Search the pattern database (`query`, `page`, `page_size`) |
| GET | `/patterns/{id}.json` | Pattern detail |

A project is linked to a pattern with the `pattern_id` field of its create and update requests.

### Queue

| Method | Route | Purpose |
|---|---|---|
| GET | `/people/{username}/queue/list.json` | List (paginated; optional `pattern_id` filter) |
| GET | `/people/{username}/queue/{id}.json` | Detail |
| POST | `/people/{username}/queue/create.json` | Add a pattern (`pattern_id`, optional `sort_order`) |
| POST | `/people/{username}/queue/{id}/update.json` | Update |
| POST | `/people/{username}/queue/{id}/reposition.json` | Move (`insert_at`, from 1) |
| DELETE | `/people/{username}/queue/{id}.json` | Remove (permanent, not used) |

Checked against the real API on 2026-12-27:

- The list is ordered by `position_in_queue`, which starts at 1, has no gaps and equals `sort_order`.
- The detail has a `user_id` but no username, so ownership is checked against the account's own list.
- `/people/{username}/queue/order.json` returns 500.
- Neither the list nor the detail returns tags.
- `create` and `update` take a `data` payload; `reposition` takes `insert_at` as a plain form field. The other entries keep their order.
- Dates are accepted as `YYYY-MM-DD`. `finish_by` is returned as `2028/02/29`, but `start_on` with a time and offset: `2028/02/01 00:00:00 -0500`.
- An empty string clears the notes, `make_for` and both dates.

### Yarn stash

| Method | Route | Purpose |
|---|---|---|
| GET | `/people/{username}/stash/list.json` | List (paginated: `page`, `page_size`, `sort`) |
| GET | `/people/{username}/stash/{id}.json` | Detail |
| GET | `/people/{username}/stash/unified/list.json` | Combined yarn + fiber list |
| POST | `/people/{username}/stash/create.json` | Create |
| POST | `/people/{username}/stash/{id}.json` | Update (`data` parameter, Stash POST type) |
| DELETE | `/people/{username}/stash/{id}.json` | Delete (permanent) |
| POST | `/people/{username}/stash/{id}/create_photo.json` | Add photo |
| POST | `/people/{username}/stash/{id}/reorder_photos.json` | Reorder photos |
| GET | `/people/{username}/stash/{id}/comments.json` | Comments |

Relevant Stash fields: `id`, `name`, `handspun` (boolean), `colorway_name`, `color_family_name`, `dye_lot`, `location`, `notes`, `packs`, `photos`, `stash_status`, `tag_names`, `yarn`, `personal_yarn_weight`, `created_at`, `updated_at`.

Checked against the real API on 2026-12-26:

- Every item of `list.json` includes `handspun` as a boolean, so no per-entry request is needed. There is no server-side filter for it.
- The name, colorway and quantities of an entry are written through the nested `pack` object (`personal_name`, `colorway`, `skeins`, `skein_length` + `length_units`, `skein_weight` + `weight_units`). Updates are partial and edit the existing pack.
- `tag_list` is separated by spaces and replaces all tags. `list.json` returns the tags in `tag_names`, unchanged. Setting tags does not change `updated_at`. Empty strings clear text fields.
- `stash_status_id`: 1 In stash, 2 All used up, 3 Will trade or sell, 4 Traded/sold/gifted, 5 In progress (handspun only, not enforced by Ravelry). An unknown ID returns 400.
- Each entry has two packs: the primary one (`primary_pack_id` null) and one for what remains.

### Fiber stash

| Method | Route | Purpose |
|---|---|---|
| GET | `/people/{username}/fiber/{id}.json` | Detail |
| POST | `/people/{username}/fiber/create.json` | Create |
| POST | `/people/{username}/fiber/{id}.json` | Update |
| DELETE | `/people/{username}/fiber/{id}.json` | Delete (permanent) |
| POST | `/people/{username}/fiber/{id}/create_photo.json` | Add photo |
| GET | `/people/{username}/fiber/{id}/comments.json` | Comments |

Helper endpoints: `/fiber_attributes.json`, `/fiber_categories.json`, `/fiber_attribute_groups.json`.

Checked against the real API on 2026-12-26:

- There is no fiber-only list. In `stash/unified/list.json` every item has the keys `stash` and `fiber_stash`, and one of them is null.
- The company is saved through `fiber_pack.personal_brand`. A top-level `fiber_company_name`, although documented, is accepted and ignored. The colorway is `fiber_pack.colorway`.
- No documented field sets the weight. `total_weight` in `fiber_pack` is accepted and ignored.
- An unknown `stash_status_id` returns 200 and blanks the status (the yarn stash returns 400). The valid IDs are the same as for yarn.
- Notes are written as `notes` but only returned as `notes_html`.
- `/fiber_attribute_groups/list.json`, the documented path, returns 302. The path in the documentation's example, `/fiber_attribute_groups.json`, works.
- The attributes and categories cannot be written to a fiber entry.

## Handspun findings

- **The API has nothing for handspun:** no endpoints and no spinning fields (WPI, twist, plies, tools, progress).
- **`POST /projects/crafts.json` returns only:** Crochet, Knitting, Loom Knitting, Machine Knitting and Weaving. No Spinning.
- **`list.json` for the configured Ravelry account returns only knitting and crochet projects.** The 21 projects in the handspun section do not appear.
- **Conclusion:** handspun projects cannot be read or updated through the API. The stash can be managed, and it has a `handspun` boolean to flag hand-spun skeins.

### How handspun works on the website (reference for the data model)

Source: official blog, https://pressable.ravelry.com/2016/07/14/thursday-tip-spinning-on-ravelry/

- Fiber lives in the **fiber stash**. From a fiber entry, the "make yarn" button creates a **handspun project**.
- Handspun projects have their own Notebook section ("handspun"), at URLs like `/people/{username}/handspun/{slug}`.
- Specific fields: grist, WPI, twist direction, tools used (spindles, wheels) and a name for each skein. They also have status, progress, start and finish dates and photos, like a regular project.
- When marked as finished, the resulting yarn appears in the **yarn stash** and can be linked to knitting projects.

Flow to model: **fiber (fiber stash)** → **handspun project (own add-on)** → **finished skein (yarn stash, `handspun: true`)** → **knitting project**.

## API license agreement

Source: https://www.ravelry.com/content/legal/api-agreement (version 1.0, updated November 6, 2020). Relevant points:

- The stated purpose of the API is to let users build applications for themselves and the Ravelry community. Personal use fits.
- Modifying, decompiling or reverse engineering the API is prohibited.
- The app must not imply it was made by, is associated with, or is endorsed by Ravelry. It must be clear who provides it.
- The API cannot be used for anything that competes with or diminishes the need for Ravelry's commercial applications. Ravelry is the arbiter. **Clarify this point in the first contact.**
- Commercial use only if the primary audience is Ravelry users, unless expressly allowed.
- If other people use the app: disclose how their data is stored and used, keep it only as long as needed, and delete it if the owner or Ravelry asks.
- Access to the API or its data cannot be sold, redistributed or syndicated.
- Contact for questions and community projects: api@ravelry.com

**Not read yet:** Ravelry's Terms of Service, which the agreement incorporates by reference.

## About Ravelry (for the proposal)

- Stack history:
  - 2009: Ruby on Rails with MySQL, Sphinx, memcached, nginx, haproxy, passenger and Tokyo Cabinet (https://tbray.org/ongoing/When/200x/2009/09/02/Ravelry, https://www.simonwillison.net/2009/Sep/3/ravelry).
  - 2013: still Rails; two people handled app, front end and ops; own servers colocated in a Boston datacenter (https://discuss.bootstrapped.fm/t/hi-im-casey-forbes-from-ravelry-com/218.html).
- Current signals (inferred from the live site on 2026-12-08, not official):
  - Still Rails, almost certainly: `authenticity-token` meta tag (Rails CSRF) and `X-Runtime` header (Rack).
  - nginx as web server.
  - Front end: Prototype.js still loaded; `X-Up-Location` / `X-Up-Method` headers suggest Unpoly for partial navigation.
  - New Relic and Plausible allowed in the Content Security Policy.
  - Actively deployed: JS bundles carry build dates in their names (April and November 2026).
  - Unknown from outside: database, Rails version, current infrastructure.
- No Ravelry job postings found.
- Team (https://www.ravelry.com/about): Jessica (founder), Cassidy (founder, coder), Mary Heather (VP of Operations) and Sarah (community support). There is also a Product Designer, Livia Nelson (https://blog.ravelry.com/welcome-livia).
- Channels: api@ravelry.com and the "Ravelry API" group on Ravelry.

## Test commands used

```bash
# Current user
curl -s -u "$RAVELRY_ACCESS_KEY:$RAVELRY_PERSONAL_KEY" https://api.ravelry.com/current_user.json

# Valid crafts for projects
curl -s -u "$RAVELRY_ACCESS_KEY:$RAVELRY_PERSONAL_KEY" -X POST https://api.ravelry.com/projects/crafts.json

# Projects (id, craft, name)
curl -s -u "$RAVELRY_ACCESS_KEY:$RAVELRY_PERSONAL_KEY" "https://api.ravelry.com/projects/$RAVELRY_USERNAME/list.json" \
  | python3 -c "import sys,json; [print(p['id'], p.get('craft_name'), p['name']) for p in json.load(sys.stdin)['projects']]"

# Stash (id, handspun, name)
curl -s -u "$RAVELRY_ACCESS_KEY:$RAVELRY_PERSONAL_KEY" "https://api.ravelry.com/people/$RAVELRY_USERNAME/stash/list.json?page_size=100" \
  | python3 -c "import sys,json; [print(s['id'], s.get('handspun'), s.get('name')) for s in json.load(sys.stdin)['stash']]"
```

## Open items

- [x] Check whether the stash summary list includes the `handspun` field: it does (see Yarn stash).
- [ ] Write `docs/design.md`: add-on data model, proposed endpoints following Ravelry conventions, MCP tools.
- [ ] Import the 21 existing handspun projects (the API does not expose them; PR 11 adds the CSV import; the data still has to be copied by hand from the website).
- [ ] Read Ravelry's Terms of Service.
- [ ] Measure plan usage with the first PR (Settings → Usage, before and after) to estimate the total.
- [ ] Draft the email to api@ravelry.com once the MVP works, clarifying the non-compete clause.

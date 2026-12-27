"""Constants of the handspun add-on."""

DEFAULT_PAGE_SIZE = 50  # like most Ravelry lists
MAX_PAGE_SIZE = 100
MAX_PAGE = 1_000_000

# Same IDs and names as Ravelry's project statuses.
PROJECT_STATUSES = {
    1: "In progress",
    2: "Finished",
    3: "Hibernating",
    4: "Frogged",
}
STATUS_ENTRIES = [{"id": id_, "name": name} for id_, name in PROJECT_STATUSES.items()]
DEFAULT_STATUS_ID = 1
FINISHED_STATUS_ID = 2

TWIST_DIRECTIONS = ("S", "Z")
MIN_PROGRESS = 0
MAX_PROGRESS = 100
MAX_NAME_LENGTH = 255
MAX_INTEGER = 2**63 - 1  # the largest whole number SQLite can store

# The CSV import: its columns, and what separates the items of a list in one cell.
IMPORT_COLUMNS = (
    "permalink",
    "name",
    "status",
    "progress",
    "started",
    "completed",
    "notes",
    "grist",
    "wpi",
    "twist_direction",
    "plies",
    "tools",
    "skein_names",
    "fiber_stash_id",
    "stash_id",
)
IMPORT_LIST_SEPARATOR = "|"

HANDSPUN_PAGE_URL = "https://www.ravelry.com/people/{username}/handspun/{ravelry_id}"

# Names under which the API may be called: this computer and its compose service.
API_HOSTS = ("localhost", "127.0.0.1", "handspun-api")

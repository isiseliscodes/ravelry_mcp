"""Constants of the handspun add-on."""

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
MAX_PAGE = 1_000_000

# Same IDs and names as Ravelry's project statuses.
PROJECT_STATUSES = {
    1: "In progress",
    2: "Finished",
    3: "Hibernating",
    4: "Frogged",
}
DEFAULT_STATUS_ID = 1
FINISHED_STATUS_ID = 2

TWIST_DIRECTIONS = ("S", "Z")
MIN_PROGRESS = 0
MAX_PROGRESS = 100
MAX_NAME_LENGTH = 255
MAX_INTEGER = 2**63 - 1  # the largest whole number SQLite can store

"""Configuration constants for the Ravelry API client."""

BASE_URL = "https://api.ravelry.com"
DEFAULT_PAGE_SIZE = 100
DEFAULT_PROJECT_PAGE_SIZE = 20
MAX_PROJECT_PAGE_SIZE = 100
PROJECT_REFERENCE_DATA_TTL_SECONDS = 3600
MAX_READ_ATTEMPTS = 3
INITIAL_RETRY_DELAY_SECONDS = 0.25
DEFAULT_CRAFT_NAME = "Knitting"
FINISHED_STATUS_NAME = "Finished"
RAVELRY_DATE_FORMAT = "%Y/%m/%d"
MIN_PROJECT_YEAR = 1900
MAX_PROJECT_YEAR = 2100
MIN_PROJECT_PROGRESS = 0
MAX_PROJECT_PROGRESS = 100
CLEARABLE_PROJECT_FIELDS = ("started", "completed", "notes")
DEFAULT_STASH_PAGE_SIZE = 20
MAX_STASH_PAGE_SIZE = 100
# Ravelry documents these IDs but has no endpoint that lists them. "name" is what
# the API returns (3 and 4: what the docs say), "permalink" the documented meaning.
STASH_STATUSES = (
    {"id": 1, "name": "In stash", "permalink": "active"},
    {"id": 2, "name": "All used up", "permalink": "used up"},
    {"id": 3, "name": "Will trade/sell", "permalink": "will trade or sell"},
    {"id": 4, "name": "Gone/sold", "permalink": "gone"},
    {"id": 5, "name": "In progress", "permalink": "in-progress"},
)
HANDSPUN_ONLY_STASH_STATUS_ID = 5
CLEARABLE_STASH_FIELDS = ("colorway", "dye_lot", "location", "notes", "tags")

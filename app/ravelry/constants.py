"""Configuration constants for the Ravelry API client."""

BASE_URL = "https://api.ravelry.com"
DEFAULT_PAGE_SIZE = 100
DEFAULT_PROJECT_PAGE_SIZE = 20
MAX_PROJECT_PAGE_SIZE = 100
DEFAULT_PATTERN_PAGE_SIZE = 10
MAX_PATTERN_PAGE_SIZE = 100
REFERENCE_DATA_TTL_SECONDS = 3600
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
# the API returns, "permalink" the meaning given in the API docs.
STASH_STATUSES = (
    {"id": 1, "name": "In stash", "permalink": "active"},
    {"id": 2, "name": "All used up", "permalink": "used up"},
    {"id": 3, "name": "Will trade or sell", "permalink": "will trade/sell"},
    {"id": 4, "name": "Traded/sold/gifted", "permalink": "gone/sold"},
    {"id": 5, "name": "In progress", "permalink": "in-progress"},
)
HANDSPUN_ONLY_STASH_STATUS_ID = 5
CLEARABLE_STASH_FIELDS = ("colorway", "dye_lot", "location", "notes", "tags")
CLEARABLE_QUEUE_FIELDS = ("notes", "make_for", "start_on", "finish_by")
MAX_MAKE_FOR_LENGTH = 128
MAX_PHOTO_BYTES = 49_000_000  # Ravelry accepts 50 MB per request, form included
JPEG_QUALITY = 95
MAX_LISTED_PHOTO_NAMES = 20
UPLOAD_TIMEOUT_SECONDS = 120.0
PHOTO_POLL_DELAYS_SECONDS = (1, 2, 3, 4, 5)
CLEARABLE_FIBER_FIELDS = ("fiber_company_name", "colorway", "location", "notes")

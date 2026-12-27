"""A fake Ravelry queue that behaves like the real one, with invented data."""

import json

from app.ravelry.errors import RavelryNotFound

BASE = "/people/sample-account/queue"


class FakeQueueClient:
    """Keeps entries in order; pattern 404 does not exist."""

    def __init__(self, size: int = 3) -> None:
        self.entries = [
            {"id": 100 + n, "pattern_id": n, "notes": "", "make_for": ""}
            for n in range(1, size + 1)
        ]
        self.writes: list[tuple[str, dict]] = []

    def order(self) -> list[int]:
        return [entry["id"] for entry in self.entries]

    def _view(self, entry: dict) -> dict:
        return {**entry, "position_in_queue": self.entries.index(entry) + 1}

    def _entry(self, queue_id: int) -> dict:
        return next(entry for entry in self.entries if entry["id"] == queue_id)

    def get(self, path, *, params=None):
        if path == f"{BASE}/list.json":
            return {
                "queued_projects": [self._view(entry) for entry in self.entries],
                "paginator": {"results": len(self.entries), "page_count": 1},
            }
        number = int(path.rsplit("/", 1)[1].removesuffix(".json"))
        if path.startswith("/patterns/"):
            if number == 404:
                raise RavelryNotFound("missing", status_code=404)
            return {"pattern": {"id": number}}
        return {"queued_project": self._view(self._entry(number))}

    def iter_pages(self, path, *, collection_key, params=None, page_size=100):
        yield from self.get(path)[collection_key]

    def post(self, path, *, data=None):
        if path.endswith("/reposition.json"):
            self.writes.append((path, dict(data)))
            entry = self._entry(int(path.split("/")[-2]))
            self.entries.remove(entry)
            self.entries.insert(data["insert_at"] - 1, entry)
            return {}
        payload = json.loads(data["data"])
        self.writes.append((path, dict(payload)))
        if path == f"{BASE}/create.json":
            entry = {"id": 900}
            self.entries.insert(payload.pop("sort_order", 999) - 1, entry)
        else:
            entry = self._entry(int(path.split("/")[-2]))
        entry.update(payload)
        for field in ("start_on", "finish_by"):
            if entry.get(field):
                entry[field] = entry[field].replace("-", "/")
        if entry.get("start_on"):  # Ravelry returns only this one with a time
            entry["start_on"] = f"{entry['start_on'][:10]} 00:00:00 -0500"
        return {"queued_project": self._view(entry)}

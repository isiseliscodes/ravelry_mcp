"""Upload photos to Ravelry and add them to knitting projects."""

from collections.abc import Callable, Mapping, Set
from dataclasses import dataclass
from threading import Lock
from time import sleep
from typing import Any
from urllib.parse import quote

from app.ravelry.constants import PHOTO_POLL_DELAYS_SECONDS
from app.ravelry.errors import (
    RavelryConnectionError,
    RavelryError,
    RavelryResponseError,
    RavelryUnconfirmedRequest,
)
from app.ravelry.photo_files import PreparedPhoto
from app.ravelry.projects import RavelryProjectsService
from app.ravelry.protocols import RavelryClient

_FILE_FIELD = "file0"
_ADD_LOCK = Lock()


@dataclass(frozen=True)
class AddedPhoto:
    """The outcome of adding a photo Ravelry accepted.

    photo is None while Ravelry is still processing it.
    """

    photo: dict[str, Any] | None


class RavelryPhotoService:
    """Add photos to the projects of one account."""

    def __init__(
        self,
        client: RavelryClient,
        projects: RavelryProjectsService,
        username: str,
        sleep_function: Callable[[float], None] = sleep,
    ) -> None:
        self._client = client
        self._projects = projects
        self._username = quote(username, safe="")
        self._sleep = sleep_function

    def add_to_project(self, project_id: int, photo: PreparedPhoto) -> AddedPhoto:
        """Upload a photo and add it to a project owned by the account."""
        # One at a time: a new photo is recognized by what changed in the project.
        with _ADD_LOCK:
            return self._add_to_project(project_id, photo)

    def _add_to_project(self, project_id: int, photo: PreparedPhoto) -> AddedPhoto:
        known_ids = self._photos_by_id(project_id).keys()  # also checks ownership
        image_id = self._upload(photo)
        try:
            self._client.post(
                f"/projects/{self._username}/{project_id}/create_photo.json",
                data={"image_id": image_id},
            )
        except RavelryError as exc:
            if _was_rejected(exc):
                raise
            added = self._wait_for_new_photo(project_id, known_ids)
            if added is None:
                raise RavelryUnconfirmedRequest(str(exc)) from exc
            return AddedPhoto(photo=added)
        return AddedPhoto(photo=self._wait_for_new_photo(project_id, known_ids))

    def _upload(self, photo: PreparedPhoto) -> int:
        """Send the file and return its image ID; no project changes yet."""
        try:
            token = self._request_token()
            answer = self._client.upload(
                "/upload/image.json",
                data={"upload_token": token},
                files={
                    _FILE_FIELD: (photo.filename, photo.content, photo.content_type)
                },
            )
        except RavelryUnconfirmedRequest as exc:
            # Nothing was added to the project, so trying again is safe.
            raise RavelryConnectionError(str(exc)) from exc
        image_id = _find_image_id(answer)
        for delay in PHOTO_POLL_DELAYS_SECONDS:
            if image_id is not None:
                return image_id
            self._sleep(delay)
            answer = self._client.get(
                "/upload/image/status.json", params={"upload_token": token}
            )
            image_id = _find_image_id(answer)
        if image_id is not None:
            return image_id
        raise RavelryResponseError("Ravelry did not report an ID for the image")

    def _request_token(self) -> str:
        response = self._client.post("/upload/request_token.json")
        token = response.get("upload_token") if isinstance(response, dict) else None
        if not isinstance(token, str) or not token:
            raise RavelryResponseError("Ravelry did not return an upload token")
        return token

    def _wait_for_new_photo(
        self, project_id: int, known_ids: Set[int]
    ) -> dict[str, Any] | None:
        """Look for the photo in the project, which Ravelry fills in later."""
        for delay in PHOTO_POLL_DELAYS_SECONDS:
            self._sleep(delay)
            try:
                photos = self._photos_by_id(project_id)
            except RavelryError:
                continue
            new_ids = photos.keys() - known_ids
            if new_ids:
                return photos[max(new_ids)]
        return None

    def _photos_by_id(self, project_id: int) -> dict[int, dict[str, Any]]:
        photos = self._projects.get_project(project_id).get("photos")
        if not isinstance(photos, list):
            return {}
        return {
            photo["id"]: photo
            for photo in photos
            if isinstance(photo, dict) and isinstance(photo.get("id"), int)
        }


def _was_rejected(error: RavelryError) -> bool:
    """Tell a certain failure from one where Ravelry may have saved the photo."""
    if isinstance(error, RavelryConnectionError):
        return not isinstance(error, RavelryUnconfirmedRequest)
    status_code = getattr(error, "status_code", None)
    return status_code is not None and 400 <= status_code < 500


def _find_image_id(answer: Any) -> int | None:
    """Read {"uploads": {"file0": {"image_id": 16}}}; None until it is ready.

    Only one file is sent per token, so its name does not matter: the status
    endpoint calls the first file "file1". The documentation shows a list.
    """
    uploads = answer.get("uploads") if isinstance(answer, Mapping) else None
    entries = [uploads] if isinstance(uploads, Mapping) else uploads
    if not isinstance(entries, list):
        return None
    for entry in entries:
        for result in entry.values() if isinstance(entry, Mapping) else ():
            image_id = result.get("image_id") if isinstance(result, Mapping) else None
            if isinstance(image_id, int):
                return image_id
    return None

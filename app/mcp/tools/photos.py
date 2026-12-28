"""MCP tool that adds local photos to Ravelry projects."""

from collections.abc import Callable
from time import sleep
from typing import Annotated

from pydantic import Field

from app.config import Settings
from app.mcp.errors import to_tool_error
from app.mcp.schemas import ProjectPhotoData, ToolSuccess
from app.mcp.tools.clients import RavelryClientFactory, create_ravelry_client
from app.ravelry.errors import RavelryError
from app.ravelry.photo_files import prepare_photo
from app.ravelry.photos import RavelryPhotoService
from app.ravelry.projects import RavelryProjectsService


def create_add_project_photo_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
    sleep_function: Callable[[float], None] = sleep,
) -> Callable[..., ToolSuccess[ProjectPhotoData]]:
    """Build the add_project_photo handler with its dependencies injected."""

    def add_project_photo(
        project_id: Annotated[int, Field(gt=0)],
        filename: Annotated[str, Field(min_length=1)],
    ) -> ToolSuccess[ProjectPhotoData]:
        """Add a photo to a knitting project in the configured account.

        filename is the name of a JPG, PNG or HEIC file in the local photos
        folder (data/photos in the connector's folder); copy photos from other
        places there first. The GPS location and all other metadata are removed
        from the uploaded copy. Calling this twice adds the photo twice, and
        photos can only be deleted on ravelry.com. If confirmed is false, Ravelry
        accepted the photo but does not show it yet: check with get_project
        before trying again, and do the same if a call times out.
        """
        try:
            photo = prepare_photo(settings.ravelry_photos_dir, filename)
            with client_factory(settings) as client:
                added = RavelryPhotoService(
                    client,
                    RavelryProjectsService(client, settings.ravelry_username),
                    settings.ravelry_username,
                    sleep_function,
                ).add_to_project(project_id, photo)
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[ProjectPhotoData](
            data=ProjectPhotoData(
                project_id=project_id,
                confirmed=added.photo is not None,
                photo=added.photo,
            )
        )

    return add_project_photo

"""The FastAPI application and its routes."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.handspun.api.page import render_projects_page
from app.handspun.api.payload import PAYLOAD_DOCUMENTATION, read_payload
from app.handspun.api.schemas import (
    ErrorResponse,
    HandspunProjectOut,
    HandspunProjectResponse,
    HandspunProjectsResponse,
)
from app.handspun.config import HandspunSettings
from app.handspun.constants import (
    API_HOSTS,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE,
    MAX_PAGE_SIZE,
)
from app.handspun.database import create_database_engine, create_session_factory
from app.handspun.domain import HandspunProject
from app.handspun.errors import HandspunNotFound, HandspunValidationError
from app.handspun.repository import SqlAlchemyHandspunRepository
from app.handspun.service import HandspunService, utc_now

Changes = Annotated[dict[str, Any], Depends(read_payload)]
_ERRORS: dict[int | str, dict[str, Any]] = {
    "4XX": {
        "model": ErrorResponse,
        "description": "400 invalid input, 403 another account, 404 not found",
    }
}


def create_app(
    settings: HandspunSettings | None = None,
    *,
    clock: Callable[[], datetime] = utc_now,
) -> FastAPI:
    """Build the API for the configured account and database."""
    settings = settings or HandspunSettings()
    account = settings.ravelry_username
    if not account:
        raise RuntimeError("Set RAVELRY_USERNAME to run the handspun API.")
    engine = create_database_engine(settings.handspun_database_url)
    service = HandspunService(
        SqlAlchemyHandspunRepository(create_session_factory(engine)),
        ZoneInfo(settings.ravelry_timezone),
        clock,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    app = FastAPI(
        title="Handspun projects",
        version="1.0.0",
        description=(
            "Local add-on for handspun projects, which the Ravelry API does not "
            "expose. Its routes, `data` payload and JSON follow Ravelry's "
            "conventions. Not made by or endorsed by Ravelry."
        ),
        lifespan=lifespan,
        responses=_ERRORS,
    )
    _add_protections(app)
    _add_error_handlers(app)

    def require_owner(username: str) -> str:
        if username.casefold() != account.casefold():
            raise HTTPException(403, "This API only serves the configured account.")
        return account

    Owner = Annotated[str, Depends(require_owner)]

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def show_projects_page() -> str:
        return render_projects_page(service.list_all_projects(account))

    prefix = "/people/{username}/handspun"

    @app.get(f"{prefix}/list.json", summary="Get handspun project list")
    def list_projects(
        owner: Owner,
        page: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 1,
        page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    ) -> HandspunProjectsResponse:
        result = service.list_projects(owner, page=page, page_size=page_size)
        return HandspunProjectsResponse.from_page(result, page, page_size)

    @app.get(f"{prefix}/{{id}}.json", summary="Get handspun project detail")
    def show_project(owner: Owner, id: int) -> HandspunProjectResponse:
        return _respond(service.get_project(owner, id))

    @app.post(
        f"{prefix}/create.json",
        summary="Create handspun project",
        openapi_extra=PAYLOAD_DOCUMENTATION,
    )
    def create_project(owner: Owner, changes: Changes) -> HandspunProjectResponse:
        return _respond(service.create_project(owner, changes))

    @app.post(
        f"{prefix}/{{id}}.json",
        summary="Update handspun project",
        openapi_extra=PAYLOAD_DOCUMENTATION,
    )
    def update_project(
        owner: Owner, id: int, changes: Changes
    ) -> HandspunProjectResponse:
        return _respond(service.update_project(owner, id, changes))

    return app


def _respond(project: HandspunProject) -> HandspunProjectResponse:
    return HandspunProjectResponse(
        handspun_project=HandspunProjectOut.from_domain(project)
    )


def _add_protections(app: FastAPI) -> None:
    """Keep websites open in a browser on this computer away from the API.

    The API has no login, so it relies on being reachable only locally. A web
    page could still send it requests: the host check stops DNS rebinding, and
    the origin check stops forms posted from other sites.
    """

    @app.middleware("http")
    async def reject_other_origins(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        origin = request.headers.get("origin")
        if origin is not None and urlsplit(origin).netloc != request.headers.get(
            "host"
        ):
            return _error(403, "Requests from other websites are not allowed.")
        return await call_next(request)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(API_HOSTS))


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HandspunValidationError)
    def invalid(_: Request, exc: HandspunValidationError) -> JSONResponse:
        return _error(400, *(str(message) for message in exc.args))

    @app.exception_handler(HandspunNotFound)
    def missing(_: Request, exc: HandspunNotFound) -> JSONResponse:
        return _error(404, str(exc))

    @app.exception_handler(RequestValidationError)
    def bad_parameters(_: Request, exc: RequestValidationError) -> JSONResponse:
        messages = [f"{error['loc'][-1]}: {error['msg']}" for error in exc.errors()]
        return _error(400, *messages)

    @app.exception_handler(HTTPException)
    def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        response = _error(exc.status_code, str(exc.detail))
        response.headers.update(exc.headers or {})
        return response


def _error(status: int, *messages: str) -> JSONResponse:
    return JSONResponse({"errors": list(messages)}, status_code=status)

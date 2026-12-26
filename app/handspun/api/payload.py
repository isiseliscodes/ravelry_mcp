"""Reading the "data" payload the two ways Ravelry accepts it."""

import json
from typing import Any
from urllib.parse import parse_qs

from fastapi import Request
from pydantic import ValidationError

from app.handspun.api.schemas import HandspunProjectPost
from app.handspun.errors import HandspunValidationError

_FORM_TYPE = "application/x-www-form-urlencoded"
_SCHEMA = HandspunProjectPost.model_json_schema()

# FastAPI cannot infer the body because it depends on the content type.
PAYLOAD_DOCUMENTATION: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            _FORM_TYPE: {
                "schema": {
                    "type": "object",
                    "required": ["data"],
                    "properties": {"data": _SCHEMA},
                },
                "encoding": {"data": {"contentType": "application/json"}},
            },
            "application/json": {"schema": _SCHEMA},
        },
    }
}


async def read_payload(request: Request) -> dict[str, Any]:
    """Return the changes sent as a "data" form field or as a raw JSON body."""
    body = await request.body()
    content_type = request.headers.get("content-type", "").partition(";")[0].strip()
    try:
        text = body.decode()
        if content_type.lower() == _FORM_TYPE:
            text = parse_qs(text).get("data", [""])[0]
        document = json.loads(text)
    except ValueError as exc:
        raise HandspunValidationError(
            'Send a JSON object in the "data" form field or as the request body.'
        ) from exc
    try:
        return HandspunProjectPost.model_validate(document).changes()
    except ValidationError as exc:
        raise HandspunValidationError(
            *(_describe(error["loc"], error["msg"]) for error in exc.errors())
        ) from exc


def _describe(location: tuple[int | str, ...], message: str) -> str:
    field = ".".join(str(part) for part in location) or "data"
    return f"{field}: {message}"

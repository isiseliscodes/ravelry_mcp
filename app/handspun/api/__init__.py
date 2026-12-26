"""Local HTTP API for handspun projects, shaped like Ravelry's."""

from app.handspun.api.application import create_app

__all__ = ["create_app"]

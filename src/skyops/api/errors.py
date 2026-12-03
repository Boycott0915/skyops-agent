from fastapi import FastAPI

from skyops.core.errors import register_exception_handlers as register


def register_exception_handlers(app: FastAPI) -> None:
    register(app)

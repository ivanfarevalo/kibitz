"""App factory: the one place that builds settings and wires everything together.

Run with `uvicorn --factory kibitz.main:create_app` so nothing happens at import time.
"""

import logging

from fastapi import FastAPI

from kibitz import __version__
from kibitz.adapters.sqlite_index import SqliteTitleIndex
from kibitz.api.errors import register_error_handlers
from kibitz.api.routes import router
from kibitz.config import Settings
from kibitz.services.lookup import LookupService


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI app. Tests pass their own settings; production reads the environment."""
    settings = settings or Settings()
    logging.basicConfig(level=settings.log_level)

    app = FastAPI(
        title="Kibitz",
        version=__version__,
        # The interactive docs are the living API contract in dev; hidden in prod.
        docs_url=None if settings.is_prod else "/docs",
        openapi_url=None if settings.is_prod else "/openapi.json",
        redoc_url=None,
    )
    app.state.settings = settings

    # Wiring: the only place that chooses concrete adapters.
    title_index = SqliteTitleIndex(settings.imdb_db_path)
    app.state.title_index = title_index
    app.state.lookup_service = LookupService(title_index)

    app.include_router(router, prefix="/api/v1")
    register_error_handlers(app)
    return app

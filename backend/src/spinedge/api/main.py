"""FastAPI application: ``uvicorn spinedge.api.main:app`` (or ``spinedge serve``).

Interactive docs are at ``/docs`` (OpenAPI generated from the response models).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from spinedge.api.data import DataStore
from spinedge.api.routes import router
from spinedge.config import Settings, get_settings
from spinedge.db.session import get_engine, init_db, make_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app. Data is loaded once at startup."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = get_engine(settings.resolved_database_url)
        init_db(engine)  # make sure newer tables (e.g. analyses) exist
        factory = make_session_factory(engine)
        with factory() as session:
            app.state.store = DataStore.load(session, settings.predictions_path)
        app.state.settings = settings
        app.state.session_factory = factory
        yield
        engine.dispose()

    app = FastAPI(
        title="SpinEdge API",
        description=(
            "Table tennis win probabilities vs bookmaker odds. Probabilities are for player A. "
            "Analyst views are AI-generated and explain the model; they are not the model."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


app = create_app()

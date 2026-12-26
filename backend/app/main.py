"""FastAPI application factory. Run with: uvicorn app.main:app"""

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, evaluation, system
from app.api.middleware import RequestSizeLimit, register_error_handlers
from app.core.config import Settings, get_settings
from app.core.container import Services, build_services
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.schemas.api import ErrorResponse

logger = logging.getLogger(__name__)


def _prepare(services: Services) -> None:
    """Build a missing index and load the embedding model without delaying startup."""
    try:
        unusable = services.store.status()["state"] != "ready"
        if services.settings.auto_ingest_on_startup and unusable:
            services.ingestion.run()
        services.embedder.embed(["warm up"])
    except AppError as exc:
        logger.warning("startup_preparation_failed", extra={"code": exc.code})


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.services = services or build_services(settings)
        threading.Thread(target=_prepare, args=(app.state.services,), daemon=True).start()
        yield

    app = FastAPI(
        title="Research Paper RAG API",
        version="1.0.0",
        lifespan=lifespan,
        responses={"4XX": {"model": ErrorResponse}, "5XX": {"model": ErrorResponse}},
    )
    app.add_middleware(RequestSizeLimit, max_bytes=settings.max_request_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )
    register_error_handlers(app)
    for module in (chat, system, evaluation):
        app.include_router(module.router, prefix="/api")
    return app


app = create_app()

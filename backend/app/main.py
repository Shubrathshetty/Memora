from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.compaction import router as compaction_router
from app.api.health import router as health_router
from app.api.keys import router as keys_router
from app.api.memories import router as memories_router
from app.api.namespaces import router as namespaces_router
from app.api.pointers import router as pointers_router
from app.api.search import router as search_router
from app.api.session import router as session_router
from app.api.stats import router as stats_router
from app.config import Settings, get_settings
from app.database import Database
from app.middleware.error_handler import ErrorEnvelopeMiddleware, register_exception_handlers
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.request_size import RequestSizeLimitMiddleware
from app.services.embedding import load_model


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or get_settings()
    database = Database(app_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.database = database
        app.state.settings = app_settings
        await database.ping()
        load_model()
        app.state.embedding_loaded = True
        try:
            yield
        finally:
            await database.dispose()

    app = FastAPI(title=app_settings.app_name, lifespan=lifespan)
    app.state.database = database
    app.state.settings = app_settings

    register_exception_handlers(app)

    app.add_middleware(ErrorEnvelopeMiddleware)
    app.add_middleware(
        RateLimitMiddleware,
        general_per_minute=app_settings.general_limit_per_minute,
        embedding_per_minute=app_settings.embedding_limit_per_minute,
        compaction_per_minute=app_settings.compaction_limit_per_minute,
    )
    app.add_middleware(
        RequestSizeLimitMiddleware,
        max_bytes=app_settings.max_request_body_bytes,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Admin-Token", "X-Requested-With"],
    )

    app.include_router(health_router)
    app.include_router(namespaces_router)
    app.include_router(keys_router)
    app.include_router(session_router)
    app.include_router(compaction_router)
    app.include_router(pointers_router)
    app.include_router(stats_router)
    app.include_router(search_router)
    app.include_router(memories_router)
    return app

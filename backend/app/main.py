"""FastAPI application factory.

Run:  uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8080 --workers 1 --no-access-log
Keep ONE worker: restored SQL (and, with STORE_MAPPINGS=false, mappings) live in this process's
memory.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker
from starlette.middleware.sessions import SessionMiddleware

from .config import Config
from .crypto import Cipher
from .db import make_engine
from .deps import csrf_protect
from .errors import install_error_handlers
from .middleware import AccessLogAndHeadersMiddleware
from .purge import purge_expired
from .restore_cache import MemoryCache
from .routers import admin, anonymize, health, jobs, session

SESSION_COOKIE = "sqlanon_session"
PURGE_INTERVAL_SECONDS = 3600
purge_log = logging.getLogger("sqlanon.purge")


def _purge_loop(app: FastAPI, stop: threading.Event) -> None:
    while not stop.wait(PURGE_INTERVAL_SECONDS):
        try:
            n = len(purge_expired(app.state.session_factory))
            if n:
                purge_log.info("purged the content of %d expired job(s)", n)
        except Exception as exc:  # noqa: BLE001 - keep the loop alive; class name only
            purge_log.error("purge failed: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Hourly purge of expired job content in a background thread (also run at container start)."""
    stop = threading.Event()
    thread = threading.Thread(target=_purge_loop, args=(app, stop), name="purge", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()


def configure_logging() -> None:
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
        )
    # uvicorn's access log includes query strings; ours (middleware.py) does not.
    logging.getLogger("uvicorn.access").disabled = True


def create_app(config: Config | None = None, engine: Engine | None = None) -> FastAPI:
    """Build the app. ``engine`` lets tests inject a prepared database; normally it is created
    from DATABASE_URL (the schema is managed by Alembic, see migrations/)."""
    cfg = config if config is not None else Config.from_env()
    cfg.validate()
    configure_logging()
    dev = cfg.is_development

    app = FastAPI(
        title="SQL Anonymizer API",
        version="2.0.0",
        # The interactive docs load their assets from a CDN: development only.
        docs_url="/api/docs" if dev else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if dev else None,
        dependencies=[Depends(csrf_protect)],
        # Starlette caps text fields at 1 MB by default; a pasted script may be larger.
        form_limits={"max_part_size": cfg.MAX_CONTENT_LENGTH, "max_files": 4, "max_fields": 20},
        lifespan=lifespan,
    )
    app.state.config = cfg
    app.state.engine = engine if engine is not None else make_engine(cfg.DATABASE_URL)
    app.state.session_factory = sessionmaker(app.state.engine, expire_on_commit=False)
    app.state.cipher = Cipher(cfg.DATA_ENCRYPTION_KEY) if cfg.STORE_MAPPINGS else None
    app.state.memory_cache = MemoryCache()
    install_error_handlers(app, cfg.MAX_CONTENT_LENGTH)
    for module in (health, session, anonymize, jobs, admin):
        app.include_router(module.router, prefix="/api")

    # Last added = outermost. The access-log/headers middleware wraps everything.
    app.add_middleware(
        SessionMiddleware,
        secret_key=cfg.SECRET_KEY,
        session_cookie=SESSION_COOKIE,
        max_age=int(cfg.SESSION_TTL_HOURS * 3600),
        same_site="strict",
        https_only=cfg.cookie_secure,
    )
    app.add_middleware(AccessLogAndHeadersMiddleware, max_body_bytes=cfg.MAX_CONTENT_LENGTH)
    return app

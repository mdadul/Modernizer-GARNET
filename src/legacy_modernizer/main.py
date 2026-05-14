"""HTTP API + optional static UI for running discover / worker / cycle from a browser."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from legacy_modernizer.api.router import api_router
from legacy_modernizer.core.config import settings
from legacy_modernizer.services.autonomous_scheduler import start_autonomous_scheduler

logger = logging.getLogger(__name__)


def _log_langsmith_status() -> None:
    """Log whether LangSmith tracing is active at startup."""
    api_key = settings.langsmith_api_key.strip()
    tracing_on = settings.langsmith_tracing
    if api_key and tracing_on:
        logger.info("LangSmith tracing ENABLED — project=%r", settings.langsmith_project)
    else:
        logger.info(
            "LangSmith tracing DISABLED (set LANGSMITH_API_KEY + LANGSMITH_TRACING=true to enable)"
        )


def create_app() -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    _log_langsmith_status()
    app = FastAPI(
        title="Legacy Modernizer",
        version="0.2.0",
        description="Run discover, worker, and governance from the web UI or curl.",
    )
    origins = [
        o.strip()
        for o in settings.modernizer_cors_origins.split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)

    start_autonomous_scheduler()

    dist = settings.modernizer_web_dist.strip()
    if dist:
        d = Path(dist).expanduser().resolve()
        if d.is_dir():
            app.mount("/", StaticFiles(directory=str(d), html=True), name="ui")

    return app


app = create_app()


def main() -> None:
    try:
        import uvicorn
    except ImportError:
        print(
            "Install FastAPI and Uvicorn: pip install fastapi 'uvicorn[standard]'",
            file=sys.stderr,
        )
        sys.exit(1)
    uvicorn.run(
        "legacy_modernizer.main:app",
        host=settings.modernizer_web_host,
        port=settings.modernizer_web_port,
        reload=settings.modernizer_web_reload,
    )

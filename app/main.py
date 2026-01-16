from __future__ import annotations

from fastapi import FastAPI

from app.config import settings
from app.db import init_db
from app.routes.metrics import router as metrics_router
from app.routes.runs import router as runs_router
from app.routes.schedules import router as schedules_router
from app.routes.targets import router as targets_router


def create_app() -> FastAPI:
    app = FastAPI(title="Consuma - API Scheduler", version="0.1.0")

    @app.on_event("startup")
    async def _startup() -> None:
        # For local-first simplicity we create tables automatically.
        # In production you'd use Alembic migrations and remove auto-create.
        await init_db()

    app.include_router(targets_router)
    app.include_router(schedules_router)
    app.include_router(runs_router)
    app.include_router(metrics_router)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "log_level": settings.log_level}

    return app


app = create_app()


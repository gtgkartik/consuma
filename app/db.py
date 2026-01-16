from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings


def create_engine() -> AsyncEngine:
    return create_async_engine(
        settings.database_url,
        pool_pre_ping=True,
        future=True,
    )


engine = create_engine()
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session


async def init_db() -> None:
    """
    Creates tables if they don't exist.
    For true production you'd use Alembic migrations; see README.
    """
    from app.models import Base  # local import to avoid import cycles

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Local-first "auto migration" for additive schema changes.
        # NOTE: for real production use Alembic; see README.
        await conn.execute(text("ALTER TABLE attempts ADD COLUMN IF NOT EXISTS response_json JSONB;"))
        await conn.execute(text("ALTER TABLE attempts ADD COLUMN IF NOT EXISTS response_text TEXT;"))


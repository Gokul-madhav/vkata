"""Async engine, session factory and the FastAPI session dependency."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.settings import ApiSettings
from app.database.tenant import TenantSession


def create_engine(settings: ApiSettings, *, pooled: bool = True) -> AsyncEngine:
    """`pooled=False` for short-lived event loops (Celery tasks run `asyncio.run` per task;
    pooled asyncpg connections can't move between loops)."""
    if not pooled:
        return create_async_engine(
            settings.database_url,
            poolclass=NullPool,
            echo=settings.database_echo,
            hide_parameters=not settings.database_echo,
        )
    return create_async_engine(
        settings.database_url,
        pool_size=settings.database_pool_size,
        pool_pre_ping=True,
        echo=settings.database_echo,
        # Error texts would carry the values: names, phone numbers, transcripts.
        hide_parameters=not settings.database_echo,
    )


def create_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False: objects stay usable after commit in async code.
    # TenantSession re-applies the RLS context at the start of every transaction.
    return async_sessionmaker(engine, expire_on_commit=False, sync_session_class=TenantSession)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """One session per request. Routes commit explicitly; anything uncommitted is rolled back."""
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise

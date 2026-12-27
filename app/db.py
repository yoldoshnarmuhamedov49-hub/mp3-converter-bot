from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def make_engine(database_url: str):
    return create_async_engine(database_url, pool_pre_ping=True)


def make_session_factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def init_db_sqlite_or_create_all(session_factory) -> None:
    """Local/SQLite uchun jadvallarni yaratadi (testlar va lokal rejim)."""
    from . import models  # noqa: F401  (modellar ro'yxatdan o'tishi uchun)

    engine = session_factory.bind
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

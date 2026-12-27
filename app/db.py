from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def pg_connect_args(database_url: str, schema: str = "") -> dict:
    """Postgres uchun connect_args: search_path (schema) va tashqi host uchun SSL."""
    if not database_url.startswith("postgresql"):
        return {}
    args: dict = {}
    if schema:
        # Jadvallar alohida schemaga tushadi (bitta bazani boshqa servis bilan bo'lishganda)
        args["server_settings"] = {"search_path": schema}
    try:
        from sqlalchemy.engine import make_url

        url = make_url(database_url)
        host = url.host or ""
    except Exception:
        host = ""
    if host and "." in host:
        # Tashqi Render Postgres hosti (dpg-...render.com) — SSL/TLS talab qiladi.
        # Ichki host (dpg-...-a, nuqtasiz) SSL siz ishlaydi.
        import ssl

        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        args["ssl"] = ctx
    return args


def make_engine(database_url: str, schema: str = ""):
    kwargs: dict = {"pool_pre_ping": True}
    connect_args = pg_connect_args(database_url, schema)
    if connect_args:
        kwargs["connect_args"] = connect_args
    return create_async_engine(database_url, **kwargs)


def make_session_factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def init_db_sqlite_or_create_all(session_factory) -> None:
    """Local/SQLite uchun jadvallarni yaratadi (testlar va lokal rejim)."""
    from . import models  # noqa: F401  (modellar ro'yxatdan o'tishi uchun)

    engine = session_factory.bind
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

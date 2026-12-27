import sys
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import Base, make_engine, make_session_factory  # noqa: E402
from app import models  # noqa: E402,F401

ADMIN_ID = 999_000_111
USER_ID = 555_000_222


@pytest.fixture()
def admin_id():
    return ADMIN_ID


@pytest.fixture()
def user_id():
    return USER_ID


@pytest_asyncio.fixture()
async def session_factory(tmp_path):
    db_file = tmp_path / "test.db"
    engine = make_engine(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = make_session_factory(engine)
    yield factory
    await engine.dispose()


@pytest_asyncio.fixture()
async def db_path(tmp_path):
    return tmp_path / "test.db"

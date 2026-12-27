"""Alembic migratsiyasi SQLite faylda to'liq ishlashini tekshiradi."""
import sqlite3

import pytest


def test_alembic_upgrade_sqlite(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config as AlembicConfig

    db = tmp_path / "mig.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db}")
    root = __import__("pathlib").Path(__file__).resolve().parents[1]
    cfg = AlembicConfig(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(cfg, "head")

    conn = sqlite3.connect(str(db))
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "access_requests", "admin_actions", "settings", "alembic_version"} <= tables
    # Migraatsiya qayta ishga tushsa ham xato bermaydi (idempotent head)
    command.upgrade(cfg, "head")

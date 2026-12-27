import pytest
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup

from app import keyboards as kb
from app import services, texts


def _flat(markup) -> list[str]:
    return [b.text for row in markup.keyboard for b in row]


def test_faqat_admin_id_egasi_admin_operator():
    admin = 8527026238
    services.ensure_admin_actor(admin, admin)
    with pytest.raises(PermissionError):
        services.ensure_admin_actor(admin + 1, admin)
    with pytest.raises(PermissionError):
        services.ensure_admin_actor(111, admin)


def test_yopiq_xabar_idni_korsatadi():
    t = texts.locked_text(123456789)
    assert "123456789" in t
    assert "to'lov va admin tasdig'i" in t


def test_user_welcome_ozbekcha():
    assert "Musiqangizni yuboring" in texts.user_welcome()


def test_tugmalar_pastda_reply_klaviatura():
    """Barcha menyular ReplyKeyboard (pastda) bo'lishi, inline (tepada xabar ostida) emas."""
    for markup in (
        kb.locked_kb(), kb.user_menu_kb(True), kb.bitrate_kb(),
        kb.duration_kb(), kb.admin_menu_kb(), kb.request_decision_kb(1),
        kb.revoke_confirm_kb(1), kb.payment_edit_kb(), kb.default_duration_kb(),
    ):
        assert isinstance(markup, ReplyKeyboardMarkup)
        assert not isinstance(markup, InlineKeyboardMarkup)


def test_locked_tugmalar():
    assert _flat(kb.locked_kb()) == [kb.BTN_PAYMENT, kb.BTN_REQUEST, kb.BTN_CHECK]


def test_user_menu_tugmalar():
    data = _flat(kb.user_menu_kb())
    assert kb.BTN_SEND in data and kb.BTN_BITRATE in data
    assert kb.BTN_MYINFO in data and kb.BTN_HELP in data
    assert kb.BTN_ADMIN_PANEL in _flat(kb.user_menu_kb(True))


def test_admin_menu_tugmalar():
    flat = _flat(kb.admin_menu_kb())
    for expected in (
        "➕ Foydalanuvchi qo'shish", "🔓 ID orqali ruxsat berish",
        "🔒 ID orqali ruxsatni o'chirish", "📋 Ruxsat berilganlar ro'yxati",
        "📨 Ruxsat so'rovlari", "🔎 ID orqali qidirish",
        "📊 Statistika", "💳 To'lov ma'lumotlarini sozlash",
        "⏳ Ruxsat muddatini sozlash",
    ):
        assert expected in flat


def test_muddat_tugmalari():
    data = _flat(kb.duration_kb(777))
    assert data[:5] == [kb.BTN_7, kb.BTN_30, kb.BTN_90, kb.BTN_LIFE, kb.BTN_CUSTOM]


def test_bitrate_tugmalar():
    flat = _flat(kb.bitrate_kb(192))
    assert any("192" in t for t in flat)
    assert any("128" in t for t in flat)
    assert any("320" in t for t in flat)


def test_config_token_envdan():
    import os

    os.environ["BOT_TOKEN"] = "123456:dummy-token-for-test"
    os.environ["ADMIN_ID"] = "999"
    os.environ.pop("DATABASE_URL", None)
    from app.config import load_config

    cfg = load_config()
    assert cfg.admin_id == 999
    assert cfg.bot_token.startswith("123456:")


def test_movie_no_shell():
    src = (__import__("pathlib").Path(__file__).parents[1] / "app" / "converter.py").read_text(encoding="utf-8")
    assert "shell=True" not in src
    assert "create_subprocess_exec" in src


def test_db_schema_config():
    import os

    os.environ["BOT_TOKEN"] = "123456:dummy-token-for-test"
    os.environ["ADMIN_ID"] = "999"
    os.environ["DB_SCHEMA"] = "mp3bot"
    from app.config import load_config

    assert load_config().database_schema == "mp3bot"
    os.environ["DB_SCHEMA"] = "bad-schema!"
    assert load_config().database_schema == ""
    os.environ.pop("DB_SCHEMA", None)


def test_pg_connect_args_ssl():
    from app.db import pg_connect_args

    ext = pg_connect_args("postgresql+asyncpg://u:p@dpg-x-a.virginia-postgres.render.com:5432/db", "mp3bot")
    assert "ssl" in ext
    assert ext["server_settings"] == {"search_path": "mp3bot"}
    internal = pg_connect_args("postgresql+asyncpg://u:p@dpg-x-a:5432/db", "mp3bot")
    assert "ssl" not in internal
    assert pg_connect_args("sqlite+aiosqlite:///./x.db", "mp3bot") == {}


def test_handlersda_inline_yoq():
    src = (__import__("pathlib").Path(__file__).parents[1] / "app" / "handlers.py").read_text(encoding="utf-8")
    assert "InlineKeyboard" not in src
    assert "callback_query" not in src

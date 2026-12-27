"""Middleware `data` dict inject qilishi va ruxsat middleware ishlashini tekshiradi.
Tarmoqqa ulanmaydi: handler javob yubormay, olingan qiymatlarni yozib qo'yadi."""
from datetime import datetime, timezone

import pytest
from aiogram import Bot, Dispatcher, Router
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Chat, Message, Update, User

from app import services
from app.config import Config
from app.middlewares import PermissionMiddleware

captured: dict = {}


@pytest.mark.asyncio
async def test_middleware_data_injection(session_factory):
    config = Config(
        bot_token="123456789:" + "A" * 35,
        admin_id=999_000_111,
        database_url="sqlite+aiosqlite:///./unused.db",
    )
    router = Router()

    @router.message()
    async def handler(message: Message, data: dict, is_allowed_user: bool, is_admin_user: bool):
        captured["data_keys"] = sorted(data.keys())
        captured["is_allowed"] = is_allowed_user
        captured["is_admin"] = is_admin_user
        captured["admin_id"] = data["config"].admin_id

    dp = Dispatcher(storage=MemoryStorage())
    limiter = services.RateLimiter(5)
    mw = PermissionMiddleware(session_factory, config, limiter)
    dp.message.middleware(mw)
    dp.callback_query.middleware(mw)
    dp.include_router(router)

    bot = Bot(token=config.bot_token)
    try:
        # Ruxsatsiz foydalanuvchi
        upd = Update(
            update_id=1,
            message=Message(
                message_id=1,
                date=datetime.now(timezone.utc),
                chat=Chat(id=555_000_222, type="private"),
                from_user=User(id=555_000_222, is_bot=False, first_name="Oddiy"),
                text="/start",
            ),
        )
        await dp.feed_update(bot, upd)
        assert captured["is_allowed"] is False
        assert captured["is_admin"] is False
        assert "config" in captured["data_keys"]
        assert "session_factory" in captured["data_keys"]
        assert "rate_limiter" in captured["data_keys"]

        # Avval ruxsat beramiz, keyin tekshiramiz — middleware har safar yangidan tekshiradi
        async with session_factory() as s:
            await services.grant_access(s, config.admin_id, config.admin_id, 555_000_222, days=30)
            await s.commit()
        await dp.feed_update(bot, upd)
        assert captured["is_allowed"] is True

        # Admin doim o'tadi
        upd_admin = Update(
            update_id=2,
            message=Message(
                message_id=2,
                date=datetime.now(timezone.utc),
                chat=Chat(id=999_000_111, type="private"),
                from_user=User(id=999_000_111, is_bot=False, first_name="Admin"),
                text="/admin",
            ),
        )
        await dp.feed_update(bot, upd_admin)
        assert captured["is_admin"] is True
        assert captured["is_allowed"] is True
    finally:
        await bot.session.close()

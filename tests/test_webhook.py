"""Webhook aiohttp ilovasi: /health va secret-token tekshiruvi (tarmoqqa ulanmaydi)."""
from datetime import datetime, timezone

import pytest
from aiohttp.test_utils import TestClient, TestServer
from aiogram import Bot, Dispatcher, Router
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Chat, Message, Update, User

from app.config import Config
from app.main import build_web_app

SECRET = "test-secret-123"


@pytest.mark.asyncio
async def test_health_va_webhook_secret(session_factory):
    config = Config(
        bot_token="123456789:" + "A" * 35,
        admin_id=999,
        database_url="sqlite+aiosqlite:///./unused.db",
        webhook_secret=SECRET,
    )
    router = Router()
    seen = {}

    @router.message()
    async def handler(message: Message):
        seen["text"] = message.text

    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    bot = Bot(token=config.bot_token)
    client = TestClient(TestServer(build_web_app(config, bot, dp)))
    try:
        await client.start_server()
        r = await client.get("/health")
        assert r.status == 200
        body = await r.json()
        assert body["status"] == "ok"

        upd = Update(
            update_id=42,
            message=Message(
                message_id=1,
                date=datetime.now(timezone.utc),
                chat=Chat(id=100, type="private"),
                from_user=User(id=100, is_bot=False, first_name="T"),
                text="/start",
            ),
        )
        payload = upd.model_dump_json()

        # Noto'g'ri secret — rad etiladi
        r = await client.post("/webhook", data=payload,
                              headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"})
        assert r.status == 401

        # To'g'ri secret — qabul qilinadi; handler fon taskda ishlaydi
        r = await client.post("/webhook", data=payload,
                              headers={"X-Telegram-Bot-Api-Secret-Token": SECRET})
        assert r.status == 200
        import asyncio

        for _ in range(50):
            if seen.get("text") == "/start":
                break
            await asyncio.sleep(0.1)
        assert seen.get("text") == "/start"
    finally:
        await client.close()
        await bot.session.close()

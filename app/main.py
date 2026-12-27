from __future__ import annotations

import asyncio
import logging
import os
import sys

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Update

from . import converter, services
from .config import load_config
from .db import Base, make_engine, make_session_factory
from .handlers import admin_router, user_router
from .middlewares import PermissionMiddleware

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger(__name__)


async def init_db(config) -> tuple[object, object]:
    engine = make_engine(config.database_url, config.database_schema)
    if config.database_schema and config.database_url.startswith("postgresql"):
        from sqlalchemy import text

        async with engine.begin() as conn:
            await conn.execute(
                text(f'CREATE SCHEMA IF NOT EXISTS "{config.database_schema}"')
            )
    factory = make_session_factory(engine)
    is_postgres = config.database_url.startswith("postgresql")
    migrated = False
    if config.run_migrations and is_postgres:
        os.environ["DB_SCHEMA"] = config.database_schema
        # Alembic async env o'zi event loop yaratadi; alohida threadda ishga tushiramiz:
        import threading

        result: dict = {}

        def _target():
            result["ok"] = _migrate_sync(config.database_url)

        t = threading.Thread(target=_target)
        t.start()
        t.join(timeout=120)
        migrated = bool(result.get("ok"))
    if not migrated:
        # SQLite yoki migratsiya bo'lmasa — modellardan jadvallar yaratamiz.
        # (Postgresda ham birinchi deployda xavfsiz: create_all mavjud jadvallarni o'tkazib yuboradi.)
        from . import models  # noqa: F401

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        if is_postgres and config.run_migrations:
            # Keyingi startlarda alembic "already exists" xatosiga tushmasligi uchun stamp
            import threading

            def _stamp_target():
                _stamp_sync(config.database_url)

            t = threading.Thread(target=_stamp_target)
            t.start()
            t.join(timeout=60)
    # Boshlang'ich sozlamalar: to'lov matni va standart muddat
    async with factory() as session:
        if config.payment_info:
            existing = await services.get_setting(session, services.PAYMENT_KEY, "")
            if not existing:
                await services.set_setting(session, services.PAYMENT_KEY, config.payment_info)
        if not await services.get_setting(session, services.DEFAULT_DURATION_KEY, ""):
            await services.set_setting(session, services.DEFAULT_DURATION_KEY, "30")
        await session.commit()
    return engine, factory


def _stamp_sync(database_url: str) -> bool:
    try:
        from alembic import command
        from alembic.config import Config as AlembicConfig

        os.environ["DATABASE_URL"] = database_url
        cfg = AlembicConfig("alembic.ini")
        command.stamp(cfg, "head")
        return True
    except Exception:
        log.exception("Alembic stamp xatosi")
        return False


def _migrate_sync(database_url: str) -> bool:
    """Alembic upgrade head — sinxron chaqiriladi (env.py o'zi loop yaratadi),
    alohida threadda ishlatiladi."""
    try:
        from alembic import command
        from alembic.config import Config as AlembicConfig

        os.environ["DATABASE_URL"] = database_url
        cfg = AlembicConfig("alembic.ini")
        command.upgrade(cfg, "head")
        return True
    except Exception:
        log.exception("Alembic migratsiyasi xatosi")
        return False


def build_dispatcher(config, session_factory) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    mw = PermissionMiddleware(
        session_factory, config, services.RateLimiter(config.rate_limit_per_minute)
    )
    dp.message.middleware(mw)
    dp.callback_query.middleware(mw)
    dp.include_router(admin_router)
    dp.include_router(user_router)
    return dp


async def polling_main(config, bot: Bot, dp: Dispatcher) -> None:
    await bot.delete_webhook(drop_pending_updates=True)
    log.info("Bot polling rejimida ishga tushdi")
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


def build_web_app(config, bot: Bot, dp: Dispatcher) -> web.Application:
    secret = config.webhook_secret

    async def health(request: web.Request) -> web.Response:
        return web.json_response({"status": "ok", "mode": "webhook"})

    pending_tasks: set[asyncio.Task] = set()

    def _task_done(task: asyncio.Task) -> None:
        pending_tasks.discard(task)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            log.exception("Webhook update xatosi", exc_info=exc)

    async def webhook(request: web.Request) -> web.Response:
        if secret and request.headers.get("X-Telegram-Bot-Api-Secret-Token") != secret:
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            update = Update.model_validate_json(await request.text())
        except Exception:
            return web.json_response({"error": "bad update"}, status=400)
        # Telegramga darhol 200 qaytaramiz; konvertatsiya fon taskda davom etadi.
        # (Aks holda uzoq konvertatsiyada Telegram timeout qilib update'ni qayta yuboradi.)
        task = asyncio.create_task(dp.feed_update(bot, update))
        pending_tasks.add(task)
        task.add_done_callback(_task_done)
        return web.json_response({"ok": True})

    app = web.Application()
    app.router.add_get("/health", health)
    app.router.add_get("/", health)
    app.router.add_post("/webhook", webhook)
    return app


async def webhook_main(config, bot: Bot, dp: Dispatcher) -> None:
    secret = config.webhook_secret
    app = build_web_app(config, bot, dp)

    await bot.set_webhook(
        url=config.webhook_url,
        secret_token=secret or None,
        drop_pending_updates=True,
        allowed_updates=dp.resolve_used_update_types(),
    )
    log.info("Webhook o'rnatildi: ishga tushmoqda (port=%s)", config.port)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", config.port)
    await site.start()
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
        try:
            await bot.delete_webhook(drop_pending_updates=False)
        except Exception:
            pass


async def amain() -> None:
    config = load_config()
    converter.configure(config.max_parallel_conversions)
    engine, factory = await init_db(config)
    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        # Katta MP3 yuklashda Telegram so'rovi timeout bo'lmasligi uchun 180s
        session=AiohttpSession(timeout=180),
    )
    dp = build_dispatcher(config, factory)
    try:
        me = await bot.get_me()
        log.info("Botga ulandi: @%s", me.username)
        # Tepadagi "/" buyruqlar menyusini olib tashlaymiz — faqat pastdagi tugmalar bo'lsin
        try:
            await bot.set_my_commands([])
        except Exception:
            log.exception("Bot buyruqlari menyusini tozalab bo'lmadi")
        if config.effective_mode == "webhook":
            if not config.public_base_url:
                raise RuntimeError("PUBLIC_BASE_URL (yoki RENDER_EXTERNAL_URL) topilmadi")
            await webhook_main(config, bot, dp)
        else:
            await polling_main(config, bot, dp)
    finally:
        await bot.session.close()
        await engine.dispose()


def main() -> None:
    try:
        asyncio.run(amain())
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()

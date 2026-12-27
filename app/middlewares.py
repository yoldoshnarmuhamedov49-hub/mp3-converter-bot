"""Har bir xabar va callbackda ruxsatni serverda qayta tekshiradigan middleware.

Handlerlarga `data` nomi bilan kontekst dict inject qiladi:
{"config", "session_factory", "bot", "rate_limiter"}.
"""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from . import services

log = logging.getLogger(__name__)


class PermissionMiddleware(BaseMiddleware):
    def __init__(self, session_factory, config, rate_limiter):
        super().__init__()
        self.session_factory = session_factory
        self.config = config
        self.rate_limiter = rate_limiter

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        data["data"] = {
            "config": self.config,
            "session_factory": self.session_factory,
            "rate_limiter": self.rate_limiter,
            "bot": data.get("bot"),
        }
        user = getattr(event, "from_user", None)
        if user is None:
            return await handler(event, data)
        try:
            async with self.session_factory() as session:
                db_user = await services.upsert_user(
                    session, user.id, user.username, user.first_name
                )
                allowed, db_user = await services.check_permission(
                    session, user.id, self.config.admin_id
                )
                await session.commit()
        except Exception:
            log.exception("Permission middleware xatosi")
            db_user, allowed = None, user.id == self.config.admin_id
        data["db_user"] = db_user
        data["is_allowed_user"] = allowed
        data["is_admin_user"] = user.id == self.config.admin_id
        return await handler(event, data)

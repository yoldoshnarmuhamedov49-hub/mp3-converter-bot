"""Biznes mantig'i: ruxsatlar, so'rovlar, sozlamalar, rate-limit.

Barcha ruxsat tekshiruvlari shu modul orqali serverda (har bir xabar/callbackda)
qayta bajariladi — eski tugmalar ham ruxsatsiz holatda ishlamaydi.
"""
from __future__ import annotations

import logging
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import AccessRequest, AdminAction, Setting, UserRecord

log = logging.getLogger(__name__)

ALLOWED_BITRATES = (128, 192, 320)
DEFAULT_PAYMENT_TEXT = (
    "💳 To'lov ma'lumotlari:\n"
    "(Admin hali to'lov ma'lumotini kiritmagan. /admin orqali sozlash mumkin.)\n\n"
    "To'lovni amalga oshirgach «📩 Ruxsat so'rash» tugmasini bosing."
)
PAYMENT_KEY = "payment_info"
DEFAULT_DURATION_KEY = "default_duration_days"  # qiymat: kunlar soni yoki "lifetime"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def ensure_admin_actor(actor_id: int, admin_id: int) -> None:
    """Faqat ADMIN_ID egasi admin amallarini bajara oladi (username emas, ID!)."""
    if actor_id != admin_id:
        raise PermissionError("Bu amal faqat admin uchun.")


def is_expired(user: UserRecord) -> bool:
    if not user.is_allowed or user.is_lifetime:
        return False
    exp = _aware(user.expires_at)
    return exp is not None and exp <= now_utc()


async def upsert_user(
    session: AsyncSession,
    telegram_id: int,
    username: str | None = None,
    first_name: str | None = None,
) -> UserRecord:
    user = await session.get(UserRecord, telegram_id)
    if user is None:
        user = UserRecord(
            telegram_id=telegram_id,
            username=username,
            first_name=first_name,
            is_allowed=telegram_id is not None and False,
        )
        session.add(user)
    else:
        if username is not None:
            user.username = username
        if first_name is not None:
            user.first_name = first_name
    await session.flush()
    return user


async def check_permission(
    session: AsyncSession, telegram_id: int, admin_id: int
) -> tuple[bool, UserRecord | None]:
    """Har bir so'rovda chaqiriladi. Admin doim ruxsatli. Muddat tugasa yopiladi."""
    if telegram_id == admin_id:
        user = await session.get(UserRecord, telegram_id)
        return True, user
    user = await session.get(UserRecord, telegram_id)
    if user is None or not user.is_allowed:
        return False, user
    if is_expired(user):
        user.is_allowed = False
        await session.flush()
        return False, user
    return True, user


def effective_allowed(user: UserRecord | None, telegram_id: int, admin_id: int) -> bool:
    if telegram_id == admin_id:
        return True
    if user is None:
        return False
    return bool(user.is_allowed) and not is_expired(user)


async def _log_action(
    session: AsyncSession,
    admin_id: int,
    target_id: int | None,
    action: str,
    details: str | None = None,
) -> None:
    session.add(
        AdminAction(
            admin_id=admin_id, target_id=target_id, action=action, details=details
        )
    )


async def grant_access(
    session: AsyncSession,
    actor_id: int,
    admin_id: int,
    target_id: int,
    *,
    days: int | None = None,
    lifetime: bool = False,
) -> UserRecord:
    ensure_admin_actor(actor_id, admin_id)
    if target_id <= 0:
        raise ValueError("Telegram ID musbat son bo'lishi kerak")
    if not lifetime and (days is None or days <= 0):
        raise ValueError("Muddat kunlarda berilishi kerak yoki umrbod tanlang")
    user = await upsert_user(session, target_id)
    now = now_utc()
    user.is_allowed = True
    user.allowed_at = now
    user.granted_by = admin_id
    user.is_lifetime = lifetime
    user.expires_at = None if lifetime else now + timedelta(days=days)
    await _log_action(
        session,
        admin_id,
        target_id,
        "grant_lifetime" if lifetime else "grant",
        f"days={days} lifetime={lifetime}",
    )
    await session.flush()
    return user


async def revoke_access(
    session: AsyncSession, actor_id: int, admin_id: int, target_id: int
) -> UserRecord:
    ensure_admin_actor(actor_id, admin_id)
    user = await upsert_user(session, target_id)
    user.is_allowed = False
    await _log_action(session, admin_id, target_id, "revoke")
    await session.flush()
    return user


async def create_access_request(
    session: AsyncSession,
    telegram_id: int,
    username: str | None = None,
    first_name: str | None = None,
) -> tuple[AccessRequest, bool]:
    """Yangi so'rov yaratadi; pending bor bo'lsa o'shanisini qaytaradi (created=False)."""
    stmt = (
        select(AccessRequest)
        .where(
            AccessRequest.telegram_id == telegram_id,
            AccessRequest.status == "pending",
        )
        .order_by(AccessRequest.id.desc())
        .limit(1)
    )
    existing = (await session.execute(stmt)).scalars().first()
    if existing is not None:
        return existing, False
    req = AccessRequest(
        telegram_id=telegram_id, username=username, first_name=first_name
    )
    session.add(req)
    await session.flush()
    return req, True


async def decide_request(
    session: AsyncSession,
    actor_id: int,
    admin_id: int,
    target_id: int,
    *,
    approve: bool,
    days: int | None = None,
    lifetime: bool = False,
) -> None:
    ensure_admin_actor(actor_id, admin_id)
    if approve:
        await grant_access(
            session, actor_id, admin_id, target_id, days=days, lifetime=lifetime
        )
    stmt = select(AccessRequest).where(
        AccessRequest.telegram_id == target_id,
        AccessRequest.status == "pending",
    )
    for req in (await session.execute(stmt)).scalars().all():
        req.status = "approved" if approve else "rejected"
        req.decided_at = now_utc()
        req.decided_by = admin_id
    if not approve:
        await _log_action(session, admin_id, target_id, "reject_request")
    await session.flush()


async def get_setting(session: AsyncSession, key: str, default: str = "") -> str:
    row = await session.get(Setting, key)
    return row.value if row is not None else default


async def set_setting(session: AsyncSession, key: str, value: str) -> None:
    row = await session.get(Setting, key)
    if row is None:
        session.add(Setting(key=key, value=value))
    else:
        row.value = value
    await session.flush()


async def get_payment_info(session: AsyncSession, env_default: str = "") -> str:
    return await get_setting(
        session, PAYMENT_KEY, env_default.strip() or DEFAULT_PAYMENT_TEXT
    )


async def set_bitrate(session: AsyncSession, user: UserRecord, bitrate: int) -> None:
    if bitrate not in ALLOWED_BITRATES:
        raise ValueError(f"Bitrate {ALLOWED_BITRATES} dan biri bo'lsin")
    user.bitrate = bitrate
    await session.flush()


async def increment_conversions(session: AsyncSession, user: UserRecord) -> None:
    user.conversions_count = (user.conversions_count or 0) + 1
    await session.flush()


async def list_allowed(session: AsyncSession, limit: int = 50) -> list[UserRecord]:
    now = now_utc()
    stmt = (
        select(UserRecord)
        .where(UserRecord.is_allowed.is_(True))
        .order_by(UserRecord.telegram_id)
        .limit(limit)
    )
    users = list((await session.execute(stmt)).scalars().all())
    # Muddatdan o'tganlarni ro'yxatdan yashirish
    return [
        u for u in users if u.is_lifetime or _aware(u.expires_at) is None or _aware(u.expires_at) > now
    ]


async def pending_requests(session: AsyncSession, limit: int = 50) -> list[AccessRequest]:
    stmt = (
        select(AccessRequest)
        .where(AccessRequest.status == "pending")
        .order_by(AccessRequest.created_at)
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars().all())


async def stats(session: AsyncSession, admin_id: int) -> dict:
    total_users = await session.scalar(select(func.count()).select_from(UserRecord))
    allowed = await list_allowed(session, limit=100000)
    pending = await session.scalar(
        select(func.count())
        .select_from(AccessRequest)
        .where(AccessRequest.status == "pending")
    )
    total_conv = await session.scalar(
        select(func.coalesce(func.sum(UserRecord.conversions_count), 0))
    )
    actions = await session.scalar(select(func.count()).select_from(AdminAction))
    return {
        "total_users": int(total_users or 0),
        "allowed": len(allowed),
        "pending_requests": int(pending or 0),
        "total_conversions": int(total_conv or 0),
        "admin_actions": int(actions or 0),
        "admin_allowed": True,
    }


class RateLimiter:
    """Oddiy in-memory rate-limit: user -> tugma (timestamp) deque."""

    def __init__(self, limit_per_minute: int = 5, window_sec: int = 60):
        self.limit = limit_per_minute
        self.window = window_sec
        self._hits: dict[int, deque] = defaultdict(deque)

    def allow(self, telegram_id: int) -> bool:
        now = now_utc().timestamp()
        dq = self._hits[telegram_id]
        while dq and dq[0] <= now - self.window:
            dq.popleft()
        if len(dq) >= self.limit:
            return False
        dq.append(now)
        return True

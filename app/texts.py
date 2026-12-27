from __future__ import annotations

from datetime import datetime

from .services import _aware


def locked_text(user_id: int) -> str:
    return (
        "🔒 Botdan foydalanish uchun to'lov va admin tasdig'i kerak.\n"
        f"Sizning ID raqamingiz: <code>{user_id}</code>\n\n"
        "To'lovdan so'ng «📩 Ruxsat so'rash» tugmasini bosing."
    )


def payment_text(payment_info: str) -> str:
    return payment_info.strip()


def user_welcome() -> str:
    return "🎵 Salom! Musiqangizni yuboring. Men uni magnitofon uchun MP3 formatga o'giraman."


def help_text() -> str:
    return (
        "ℹ️ <b>Yordam</b>\n\n"
        "🎵 Musiqa yuborish — audio yoki fayl sifatida MP3, WAV, FLAC, M4A, AAC, "
        "OGG, OPUS, WMA, MP4 audio yuboring.\n"
        "⚙️ Bitrate tanlash — 128 / 192 / 320 kbps (standart 192).\n"
        "👤 Mening ruxsatim — ruxsat holati va tugash sanasi.\n\n"
        "Fayl Telegram orqali yuboriladi, bot uni 44100 Hz stereo MP3 ga "
        "o'girib, document sifatida qaytaradi. Ovoz balandlatilmaydi."
    )


def fmt_dt(dt: datetime | None) -> str:
    dt = _aware(dt)
    return dt.strftime("%d.%m.%Y %H:%M") if dt else "—"


def my_permission_text(user, telegram_id: int, is_admin: bool) -> str:
    if is_admin:
        holat, tugash = "✅ Faol (admin — umrbod)", "Umrbod"
        count = user.conversions_count if user else 0
        bitrate = user.bitrate if user else 192
    elif user is None:
        holat, tugash, count, bitrate = "🔒 Ruxsat yo'q", "—", 0, 192
    elif user.is_lifetime:
        holat, tugash = "✅ Faol (umrbod)", "Umrbod"
        count, bitrate = user.conversions_count, user.bitrate
    elif user.is_allowed:
        holat, tugash = "✅ Faol", fmt_dt(user.expires_at)
        count, bitrate = user.conversions_count, user.bitrate
    else:
        holat, tugash = "🔒 Ruxsat yo'q / tugagan", fmt_dt(user.expires_at)
        count, bitrate = user.conversions_count, user.bitrate
    return (
        "👤 <b>Mening ruxsatim</b>\n\n"
        f"Telegram ID: <code>{telegram_id}</code>\n"
        f"Holat: {holat}\n"
        f"Tugash sanasi: {tugash}\n"
        f"Konvertatsiyalar soni: {count}\n"
        f"Joriy bitrate: {bitrate} kbps"
    )


def user_admin_info(user, telegram_id: int) -> str:
    if user is None:
        return f"🔎 ID: <code>{telegram_id}</code>\nBazada foydalanuvchi yo'q (hali /start bosmagan)."
    return (
        f"🔎 <code>{telegram_id}</code>\n"
        f"Username: @{user.username or '—'}\n"
        f"Ism: {user.first_name or '—'}\n"
        f"Ruxsat: {'✅ bor' if user.is_allowed else '🔒 yoq'}\n"
        f"Umrbod: {'✅' if user.is_lifetime else '❌'}\n"
        f"Tugash: {fmt_dt(user.expires_at) if not user.is_lifetime else 'Umrbod'}\n"
        f"Konvertatsiyalar: {user.conversions_count}\n"
        f"Bitrate: {user.bitrate} kbps"
    )

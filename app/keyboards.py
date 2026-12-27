"""Pastdagi (reply) klaviaturalar — inline tugmalar umuman ishlatilmaydi.

Barcha tugmalar ekran pastida, yozuv maydonining ustida chiqadi.
"""
from __future__ import annotations

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup


def _kb(rows: list[list[str]]) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=t) for t in row] for row in rows],
        resize_keyboard=True,
        one_time_keyboard=False,
    )


# Tugma matnlari (handlerlar shu matnlarni ushlaydi)
BTN_PAYMENT = "💳 To'lov haqida"
BTN_REQUEST = "📩 Ruxsat so'rash"
BTN_CHECK = "🔄 Ruxsatni tekshirish"
BTN_SEND = "🎵 Musiqa yuborish"
BTN_BITRATE = "⚙️ Bitrate tanlash"
BTN_MYINFO = "👤 Mening ruxsatim"
BTN_HELP = "ℹ️ Yordam"
BTN_ADMIN_PANEL = "🛠 Admin panel"
BTN_BACK_USER = "⬅️ Orqaga"
BTN_BACK_ADMIN = "⬅️ Admin menyu"
BTN_7 = "7 kun"
BTN_30 = "30 kun"
BTN_90 = "90 kun"
BTN_LIFE = "♾ Umrbod"
BTN_CUSTOM = "✏️ Maxsus muddat (kun)"
BTN_PAYMENT_EDIT = "✏️ Yangi to'lov matni"


def locked_kb() -> ReplyKeyboardMarkup:
    return _kb([[BTN_PAYMENT], [BTN_REQUEST], [BTN_CHECK]])


def user_menu_kb(is_admin: bool = False) -> ReplyKeyboardMarkup:
    rows = [[BTN_SEND, BTN_BITRATE], [BTN_MYINFO, BTN_HELP]]
    if is_admin:
        rows.append([BTN_ADMIN_PANEL])
    return _kb(rows)


def bitrate_kb(selected: int = 192) -> ReplyKeyboardMarkup:
    rows = []
    for br in (128, 192, 320):
        mark = " ✅" if br == selected else ""
        rows.append([f"{br} kbps{mark}"])
    rows.append([BTN_BACK_USER])
    return _kb(rows)


def duration_kb(target_id: int | None = None) -> ReplyKeyboardMarkup:
    return _kb([[BTN_7], [BTN_30], [BTN_90], [BTN_LIFE], [BTN_CUSTOM], [BTN_BACK_ADMIN]])


def request_decision_kb(target_id: int) -> ReplyKeyboardMarkup:
    return _kb([[f"✅ Tasdiqlash: {target_id}"], [f"❌ Rad etish: {target_id}"]])


def admin_menu_kb() -> ReplyKeyboardMarkup:
    return _kb([
        ["➕ Foydalanuvchi qo'shish", "🔓 ID orqali ruxsat berish"],
        ["🔒 ID orqali ruxsatni o'chirish", "📋 Ruxsat berilganlar ro'yxati"],
        ["📨 Ruxsat so'rovlari", "🔎 ID orqali qidirish"],
        ["📊 Statistika", "💳 To'lov ma'lumotlarini sozlash"],
        ["⏳ Ruxsat muddatini sozlash"],
    ])


def revoke_kb(target_id: int) -> ReplyKeyboardMarkup:
    return _kb([[f"🔒 O'chirish: {target_id}"], [BTN_BACK_ADMIN]])


def revoke_confirm_kb(target_id: int) -> ReplyKeyboardMarkup:
    return _kb([[f"🔒 Ha, o'chirish: {target_id}"], [BTN_BACK_ADMIN]])


def payment_edit_kb() -> ReplyKeyboardMarkup:
    return _kb([[BTN_PAYMENT_EDIT], [BTN_BACK_ADMIN]])


def default_duration_kb() -> ReplyKeyboardMarkup:
    return _kb([
        ["⏳ Standart: 7 kun"],
        ["⏳ Standart: 30 kun"],
        ["⏳ Standart: 90 kun"],
        ["⏳ Standart: umrbod"],
        [BTN_BACK_ADMIN],
    ])


def back_admin_kb() -> ReplyKeyboardMarkup:
    return _kb([[BTN_BACK_ADMIN]])


def back_user_kb() -> ReplyKeyboardMarkup:
    return _kb([[BTN_BACK_USER], [BTN_SEND]])


def remove_kb() -> ReplyKeyboardMarkup:
    from aiogram.types import ReplyKeyboardRemove

    return ReplyKeyboardRemove()

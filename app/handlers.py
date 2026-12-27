from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import FSInputFile, Message

from . import keyboards as kb
from . import services, texts
from .config import Config
from .converter import ALLOWED_EXTENSIONS, ConversionError, _safe_input_name, converted_mp3

log = logging.getLogger(__name__)

user_router = Router(name="user")
admin_router = Router(name="admin")


class AdminFlow(StatesGroup):
    grant_id = State()
    revoke_id = State()
    search_id = State()
    custom_days = State()
    payment_info = State()
    duration_pick = State()


# ---------------------------------------------------------------- helpers
def _cfg(data: dict) -> Config:
    return data["config"]


def _sf(data: dict):
    return data["session_factory"]


async def _fresh_allowed(data: dict, telegram_id: int) -> tuple[bool, object | None]:
    """Har safar ruxsatni yangidan tekshiradi (eski tugmalar ham bloklanadi)."""
    cfg = _cfg(data)
    async with _sf(data)() as session:
        allowed, user = await services.check_permission(session, telegram_id, cfg.admin_id)
        await session.commit()
        return allowed, user


async def _ensure_admin(message: Message, data: dict) -> bool:
    """Matn yuborgan odamning ID si adminligini tekshiradi (username emas, ID)."""
    cfg = _cfg(data)
    try:
        services.ensure_admin_actor(message.from_user.id, cfg.admin_id)
        return True
    except PermissionError:
        await message.answer("⛔ Bu amal faqat admin uchun.")
        return False


async def _parse_tid(text: str) -> int | None:
    text = (text or "").strip().replace("@", "")
    try:
        v = int(text)
    except ValueError:
        return None
    return v if v > 0 else None


async def _tid_from_button(text: str) -> int | None:
    """'✅ Tasdiqlash: 12345' kabi tugma matnidan ID ni ajratadi."""
    tail = (text or "").rsplit(":", 1)[-1].strip()
    return await _parse_tid(tail)


async def _notify_user(bot, telegram_id: int, text: str, reply_markup=None) -> None:
    try:
        await bot.send_message(telegram_id, text, reply_markup=reply_markup)
    except TelegramAPIError:
        log.info("Foydalanuvchiga xabar yuborib bo'lmadi: %s", telegram_id)


async def _grant_and_notify(data, target_id: int, days=None, lifetime=False) -> str:
    cfg = _cfg(data)
    async with _sf(data)() as session:
        await services.decide_request(
            session, cfg.admin_id, cfg.admin_id, target_id,
            approve=True, days=days, lifetime=lifetime,
        )
        await session.commit()
    muddat = "umrbod" if lifetime else f"{days} kun"
    await _notify_user(
        data["bot"],
        target_id,
        f"✅ Ruxsat tasdiqlandi! Botdan foydalanishingiz mumkin (muddat: {muddat}).\n"
        "Endi /start bosing va musiqangizni yuboring.",
        reply_markup=kb.user_menu_kb(False),
    )
    return muddat


async def _admin_home_text(data) -> str:
    cfg = _cfg(data)
    async with _sf(data)() as session:
        st = await services.stats(session, cfg.admin_id)
    return (
        "🛠 <b>Admin panel</b>\n\n"
        f"👥 Jami foydalanuvchilar: {st['total_users']}\n"
        f"✅ Faol ruxsatlar: {st['allowed']}\n"
        f"📨 Kutilayotgan so'rovlar: {st['pending_requests']}\n"
        f"🎵 Jami konvertatsiyalar: {st['total_conversions']}"
    )


async def _show_duration_picker(message: Message, state: FSMContext, target_id: int, note: str = ""):
    await state.update_data(grant_target_id=target_id)
    await state.set_state(AdminFlow.duration_pick)
    txt = f"⏳ <code>{target_id}</code> uchun muddat tanlang:"
    if note:
        txt = note + "\n\n" + txt
    await message.answer(txt, reply_markup=kb.duration_kb(target_id))


# ---------------------------------------------------------------- ADMIN: FSM holat handlerlari
# (Ushbu handlerlar tanlangan holatda birinchi ishlaydi; menyu tugmalari
#  pastdagi handlerlarga tushishi uchun holat FSM orqali tozalanadi.)
@admin_router.message(Command("admin"))
async def cmd_admin(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.clear()
    await message.answer(await _admin_home_text(data), reply_markup=kb.admin_menu_kb())


@admin_router.message(Command("cancel"))
async def adm_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("❌ Bekor qilindi.")


@admin_router.message(AdminFlow.duration_pick)
async def fsm_duration_pick(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        await state.clear()
        return
    text = (message.text or "").strip()
    if text == kb.BTN_BACK_ADMIN:
        await state.clear()
        await message.answer(await _admin_home_text(data), reply_markup=kb.admin_menu_kb())
        return
    st = await state.get_data()
    tid = st.get("grant_target_id")
    if tid is None:
        await state.clear()
        await message.answer("❌ Maqsad ID topilmadi. Qayta /admin bosing.", reply_markup=kb.admin_menu_kb())
        return
    if text == kb.BTN_CUSTOM:
        await state.set_state(AdminFlow.custom_days)
        await message.answer("✏️ Maxsus muddatni kunlarda yuboring (masalan: 14):")
        return
    days_map = {kb.BTN_7: 7, kb.BTN_30: 30, kb.BTN_90: 90}
    try:
        if text == kb.BTN_LIFE:
            muddat = await _grant_and_notify(data, int(tid), lifetime=True)
        elif text in days_map:
            muddat = await _grant_and_notify(data, int(tid), days=days_map[text])
        else:
            await message.answer("⏳ Muddatni pastdagi tugmalardan tanlang:", reply_markup=kb.duration_kb(int(tid)))
            return
    except Exception:
        log.exception("Ruxsat berishda xato")
        await message.answer("❌ Xato yuz berdi.", reply_markup=kb.admin_menu_kb())
        await state.clear()
        return
    await state.clear()
    await message.answer(
        f"✅ <code>{tid}</code> ga ruxsat berildi (muddat: {muddat}).",
        reply_markup=kb.admin_menu_kb(),
    )


@admin_router.message(AdminFlow.grant_id)
async def fsm_grant_id(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        await state.clear()
        return
    tid = await _parse_tid(message.text or "")
    if tid is None:
        await message.answer("❌ Noto'g'ri ID. Faqat raqam yuboring:")
        return
    await _show_duration_picker(message, state, tid)


@admin_router.message(AdminFlow.custom_days)
async def fsm_custom_days(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        await state.clear()
        return
    try:
        days = int((message.text or "").strip())
        if not (1 <= days <= 3650):
            raise ValueError
    except ValueError:
        await message.answer("❌ Kunlar sonini to'g'ri yuboring (1–3650):")
        return
    st = await state.get_data()
    tid = st.get("grant_target_id")
    await state.clear()
    if tid is None:
        await message.answer("❌ Maqsad ID topilmadi, qayta /admin bosing.", reply_markup=kb.admin_menu_kb())
        return
    muddat = await _grant_and_notify(data, int(tid), days=days)
    await message.answer(f"✅ <code>{tid}</code> ga {muddat} ruxsat berildi.", reply_markup=kb.admin_menu_kb())


@admin_router.message(AdminFlow.revoke_id)
async def fsm_revoke_id(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        await state.clear()
        return
    tid = await _parse_tid(message.text or "")
    if tid is None:
        await message.answer("❌ Noto'g'ri ID. Faqat raqam yuboring:")
        return
    await state.clear()
    async with _sf(data)() as session:
        user = await session.get(services.UserRecord, tid)
        info = texts.user_admin_info(user, tid)
    await message.answer(info + "\n\nO'chirish uchun tugmani bosing:", reply_markup=kb.revoke_confirm_kb(tid))


@admin_router.message(AdminFlow.search_id)
async def fsm_search_id(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        await state.clear()
        return
    tid = await _parse_tid(message.text or "")
    if tid is None:
        await message.answer("❌ Noto'g'ri ID. Faqat raqam yuboring:")
        return
    async with _sf(data)() as session:
        user = await session.get(services.UserRecord, tid)
        info = texts.user_admin_info(user, tid)
    await _show_duration_picker(message, state, tid, note=info)


@admin_router.message(AdminFlow.payment_info)
async def fsm_payment_info(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        await state.clear()
        return
    text = (message.text or "").strip()
    if not text:
        await message.answer("❌ Bo'sh matn yuborildi. Qayta yuboring yoki /cancel bosing:")
        return
    async with _sf(data)() as session:
        await services.set_setting(session, services.PAYMENT_KEY, text)
        await session.commit()
    await state.clear()
    await message.answer("✅ To'lov ma'lumoti saqlandi.", reply_markup=kb.admin_menu_kb())


# ---------------------------------------------------------------- ADMIN menyu tugmalari
@admin_router.message(F.text.in_({kb.BTN_ADMIN_PANEL, kb.BTN_BACK_ADMIN}), StateFilter("*"))
async def adm_home(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.clear()
    await message.answer(await _admin_home_text(data), reply_markup=kb.admin_menu_kb())


@admin_router.message(F.text.in_({"➕ Foydalanuvchi qo'shish", "🔓 ID orqali ruxsat berish"}), StateFilter("*"))
async def adm_grant_ask(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.set_state(AdminFlow.grant_id)
    await message.answer("🔓 Ruxsat beriladigan Telegram ID ni yuboring (faqat raqam):")


@admin_router.message(F.text == "🔒 ID orqali ruxsatni o'chirish", StateFilter("*"))
async def adm_revoke_ask(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.set_state(AdminFlow.revoke_id)
    await message.answer("🔒 Ruxsati o'chiriladigan Telegram ID ni yuboring:")


@admin_router.message(F.text == "📋 Ruxsat berilganlar ro'yxati", StateFilter("*"))
async def adm_list(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.clear()
    async with _sf(data)() as session:
        users = await services.list_allowed(session, limit=10)
    if not users:
        await message.answer("📋 Ruxsat berilgan foydalanuvchilar yo'q.", reply_markup=kb.admin_menu_kb())
        return
    lines = []
    for u in users:
        muddat = "umrbod" if u.is_lifetime else texts.fmt_dt(u.expires_at)
        lines.append(
            f"👤 <code>{u.telegram_id}</code> @{u.username or '—'} {u.first_name or ''} "
            f"| Tugash: {muddat} | 🎵 {u.conversions_count}"
        )
    await message.answer(
        "📋 <b>Ruxsat berilganlar</b> (o'chirish uchun pastdan ID ni tanlang):\n\n" + "\n".join(lines),
        reply_markup=_kb_many_revoke(users),
    )


def _kb_many_revoke(users) -> kb.ReplyKeyboardMarkup:
    rows = [[f"🔒 O'chirish: {u.telegram_id}"] for u in users[:10]]
    rows.append([kb.BTN_BACK_ADMIN])
    return kb._kb(rows)  # type: ignore[attr-defined]


@admin_router.message(F.text == "📨 Ruxsat so'rovlari", StateFilter("*"))
async def adm_requests(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.clear()
    async with _sf(data)() as session:
        reqs = await services.pending_requests(session, limit=20)
    if not reqs:
        await message.answer("📨 Kutilayotgan ruxsat so'rovlari yo'q.", reply_markup=kb.admin_menu_kb())
        return
    lines = [
        f"📩 <code>{r.telegram_id}</code> @{r.username or '—'} {r.first_name or ''}"
        for r in reqs
    ]
    rows = []
    for r in reqs[:10]:
        rows.append([f"✅ Tasdiqlash: {r.telegram_id}", f"❌ Rad etish: {r.telegram_id}"])
    rows.append([kb.BTN_BACK_ADMIN])
    await message.answer(
        "📨 <b>Kutilayotgan so'rovlar</b>:\n\n" + "\n".join(lines),
        reply_markup=kb._kb(rows),  # type: ignore[attr-defined]
    )


@admin_router.message(F.text == "🔎 ID orqali qidirish", StateFilter("*"))
async def adm_search_ask(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.set_state(AdminFlow.search_id)
    await message.answer("🔎 Qidiriladigan Telegram ID ni yuboring:")


@admin_router.message(F.text == "📊 Statistika", StateFilter("*"))
async def adm_stats(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.clear()
    cfg = _cfg(data)
    async with _sf(data)() as session:
        st = await services.stats(session, cfg.admin_id)
    await message.answer(
        "📊 <b>Statistika</b>\n\n"
        f"👥 Jami foydalanuvchilar: {st['total_users']}\n"
        f"✅ Faol ruxsatlar: {st['allowed']}\n"
        f"📨 Kutilayotgan so'rovlar: {st['pending_requests']}\n"
        f"🎵 Jami konvertatsiyalar: {st['total_conversions']}\n"
        f"🛠 Admin amallari tarixi: {st['admin_actions']}",
        reply_markup=kb.admin_menu_kb(),
    )


@admin_router.message(F.text == "💳 To'lov ma'lumotlarini sozlash", StateFilter("*"))
async def adm_payment(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.clear()
    cfg = _cfg(data)
    async with _sf(data)() as session:
        info = await services.get_payment_info(session, cfg.payment_info)
    await message.answer(f"💳 Joriy to'lov matni:\n\n{info}", reply_markup=kb.payment_edit_kb())


@admin_router.message(F.text == kb.BTN_PAYMENT_EDIT, StateFilter("*"))
async def adm_payment_edit(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.set_state(AdminFlow.payment_info)
    await message.answer(
        "✏️ Yangi to'lov matnini yuboring (karta raqami, summa va boshqalar). "
        "Bekor qilish uchun /cancel yuboring."
    )


@admin_router.message(F.text == "⏳ Ruxsat muddatini sozlash", StateFilter("*"))
async def adm_duration(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.clear()
    async with _sf(data)() as session:
        cur = await services.get_setting(session, services.DEFAULT_DURATION_KEY, "30")
    await message.answer(
        f"⏳ Standart ruxsat muddati: <b>{cur}</b>.\n"
        "Yangi ruxsat berishda muddat tanlash oynasi chiqadi; bu qiymat sozlama sifatida saqlanadi.",
        reply_markup=kb.default_duration_kb(),
    )


@admin_router.message(F.text.startswith("⏳ Standart:"), StateFilter("*"))
async def adm_default_duration(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.clear()
    tail = (message.text or "").rsplit(":", 1)[-1].strip()
    val = "umrbod" if tail == "umrbod" else tail
    if val not in ("7", "30", "90", "umrbod"):
        await message.answer("❌ Noto'g'ri qiymat.", reply_markup=kb.admin_menu_kb())
        return
    async with _sf(data)() as session:
        await services.set_setting(session, services.DEFAULT_DURATION_KEY, val)
        await session.commit()
    await message.answer(f"⏳ Standart muddat saqlandi: {val}", reply_markup=kb.admin_menu_kb())


# Dinamik tugmalar: ✅ Tasdiqlash: ID / ❌ Rad etish: ID / 🔒 O'chirish: ID
@admin_router.message(F.text.startswith("✅ Tasdiqlash:"), StateFilter("*"))
async def req_approve(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    tid = await _tid_from_button(message.text or "")
    if tid is None:
        await message.answer("❌ ID o'qib bo'lmadi.", reply_markup=kb.admin_menu_kb())
        return
    await _show_duration_picker(message, state, tid)


@admin_router.message(F.text.startswith("❌ Rad etish:"), StateFilter("*"))
async def req_reject(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.clear()
    cfg = _cfg(data)
    tid = await _tid_from_button(message.text or "")
    if tid is None:
        await message.answer("❌ ID o'qib bo'lmadi.", reply_markup=kb.admin_menu_kb())
        return
    async with _sf(data)() as session:
        await services.decide_request(session, cfg.admin_id, cfg.admin_id, tid, approve=False)
        await session.commit()
    await _notify_user(
        data["bot"], tid,
        "❌ Ruxsat so'rovingiz admin tomonidan rad etildi.",
        reply_markup=kb.locked_kb(),
    )
    await message.answer(f"❌ <code>{tid}</code> rad etildi.", reply_markup=kb.admin_menu_kb())


@admin_router.message(F.text.startswith("🔒 O'chirish:"), StateFilter("*"))
async def adm_revoke1(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.clear()
    tid = await _tid_from_button(message.text or "")
    if tid is None:
        await message.answer("❌ ID o'qib bo'lmadi.", reply_markup=kb.admin_menu_kb())
        return
    async with _sf(data)() as session:
        user = await session.get(services.UserRecord, tid)
        info = texts.user_admin_info(user, tid)
    await message.answer(
        info + "\n\n🔒 Ruxsatni o'chirishni tasdiqlaysizmi?",
        reply_markup=kb.revoke_confirm_kb(tid),
    )


@admin_router.message(F.text.startswith("🔒 Ha, o'chirish:"), StateFilter("*"))
async def adm_revoke2(message: Message, data: dict, state: FSMContext):
    if not await _ensure_admin(message, data):
        return
    await state.clear()
    cfg = _cfg(data)
    tid = await _tid_from_button(message.text or "")
    if tid is None:
        await message.answer("❌ ID o'qib bo'lmadi.", reply_markup=kb.admin_menu_kb())
        return
    async with _sf(data)() as session:
        await services.revoke_access(session, cfg.admin_id, cfg.admin_id, tid)
        await session.commit()
    await _notify_user(
        data["bot"], tid,
        "🔒 Admin ruxsatingizni bekor qildi. Botdan foydalana olmaysiz.",
        reply_markup=kb.locked_kb(),
    )
    await message.answer(f"🔒 <code>{tid}</code> ruxsati o'chirildi.", reply_markup=kb.admin_menu_kb())


# ---------------------------------------------------------------- /start va yordamchilar
@user_router.message(CommandStart())
async def cmd_start(message: Message, data: dict, is_allowed_user: bool, is_admin_user: bool):
    if is_admin_user or is_allowed_user:
        await message.answer(texts.user_welcome(), reply_markup=kb.user_menu_kb(is_admin_user))
    else:
        await message.answer(
            texts.locked_text(message.from_user.id), reply_markup=kb.locked_kb()
        )


@user_router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("❌ Bekor qilindi.")


# ---------------------------------------------------------------- Yopiq menyu (pastdagi tugmalar)
@user_router.message(F.text == kb.BTN_PAYMENT, StateFilter("*"))
async def locked_payment(message: Message, data: dict, is_admin_user: bool):
    cfg = _cfg(data)
    async with _sf(data)() as session:
        info = await services.get_payment_info(session, cfg.payment_info)
    allowed, _ = await _fresh_allowed(data, message.from_user.id)
    menu = kb.user_menu_kb(is_admin_user) if allowed else kb.locked_kb()
    await message.answer(texts.payment_text(info), reply_markup=menu)


@user_router.message(F.text == kb.BTN_REQUEST, StateFilter("*"))
async def locked_request(message: Message, data: dict):
    cfg = _cfg(data)
    u = message.from_user
    allowed, _ = await _fresh_allowed(data, u.id)
    if allowed:
        await message.answer("✅ Sizda allaqachon ruxsat bor!", reply_markup=kb.user_menu_kb(u.id == cfg.admin_id))
        return
    async with _sf(data)() as session:
        req, created = await services.create_access_request(session, u.id, u.username, u.first_name)
        await session.commit()
    if created:
        uname = f"@{u.username}" if u.username else "—"
        await _notify_user(
            data["bot"],
            cfg.admin_id,
            "📩 <b>Yangi ruxsat so'rovi</b>\n"
            f"ID: <code>{u.id}</code>\nUsername: {uname}\nIsm: {u.first_name or '—'}\n\n"
            "Tasdiqlash yoki rad etish uchun pastdagi tugmani bosing:",
            reply_markup=kb.request_decision_kb(u.id),
        )
        await message.answer(
            "✅ So'rovingiz adminga yuborildi. Admin tasdiqlagach botdan foydalana olasiz.",
            reply_markup=kb.locked_kb(),
        )
    else:
        await message.answer(
            "⏳ So'rovingiz allaqachon yuborilgan, admin javobini kuting.",
            reply_markup=kb.locked_kb(),
        )


@user_router.message(F.text == kb.BTN_CHECK, StateFilter("*"))
async def locked_check(message: Message, data: dict, is_admin_user: bool):
    allowed, _ = await _fresh_allowed(data, message.from_user.id)
    if allowed:
        await message.answer(texts.user_welcome(), reply_markup=kb.user_menu_kb(is_admin_user))
    else:
        await message.answer(texts.locked_text(message.from_user.id), reply_markup=kb.locked_kb())


# ---------------------------------------------------------------- Foydalanuvchi menyusi
async def _guard_allowed(message: Message, data: dict) -> tuple[bool, object | None]:
    allowed, user = await _fresh_allowed(data, message.from_user.id)
    if not allowed:
        await message.answer(texts.locked_text(message.from_user.id), reply_markup=kb.locked_kb())
    return allowed, user


@user_router.message(F.text == kb.BTN_BACK_USER, StateFilter("*"))
async def menu_home(message: Message, data: dict, is_admin_user: bool):
    allowed, _ = await _guard_allowed(message, data)
    if allowed:
        await message.answer(texts.user_welcome(), reply_markup=kb.user_menu_kb(is_admin_user))


@user_router.message(F.text == kb.BTN_SEND, StateFilter("*"))
async def menu_send(message: Message, data: dict):
    allowed, _ = await _guard_allowed(message, data)
    if allowed:
        await message.answer(
            "🎵 Musiqangizni yuboring (MP3, WAV, FLAC, M4A, AAC, OGG, OPUS, WMA yoki MP4 audio). "
            "Men uni MP3 ga o'giraman.",
            reply_markup=kb.user_menu_kb(message.from_user.id == _cfg(data).admin_id),
        )


@user_router.message(F.text == kb.BTN_BITRATE, StateFilter("*"))
async def menu_bitrate(message: Message, data: dict):
    allowed, user = await _guard_allowed(message, data)
    if allowed:
        selected = user.bitrate if user else 192
        await message.answer(
            "⚙️ Bitrate tanlang (standart: 192 kbps):", reply_markup=kb.bitrate_kb(selected)
        )


@user_router.message(F.text.startswith(("128 kbps", "192 kbps", "320 kbps")), StateFilter("*"))
async def set_bitrate(message: Message, data: dict):
    allowed, user = await _guard_allowed(message, data)
    if not allowed or user is None:
        return
    try:
        br = int((message.text or "").split()[0])
    except (ValueError, IndexError):
        return
    async with _sf(data)() as session:
        db_user = await session.get(services.UserRecord, message.from_user.id)
        await services.set_bitrate(session, db_user, br)
        await session.commit()
    await message.answer(f"✅ Bitrate {br} kbps qilib saqlandi.", reply_markup=kb.bitrate_kb(br))


@user_router.message(F.text == kb.BTN_MYINFO, StateFilter("*"))
async def menu_myinfo(message: Message, data: dict, is_admin_user: bool):
    allowed, _ = await _fresh_allowed(data, message.from_user.id)
    if not allowed and not is_admin_user:
        await message.answer(texts.locked_text(message.from_user.id), reply_markup=kb.locked_kb())
        return
    async with _sf(data)() as session:
        row = await session.get(services.UserRecord, message.from_user.id)
    await message.answer(
        texts.my_permission_text(row, message.from_user.id, is_admin_user),
        reply_markup=kb.user_menu_kb(is_admin_user),
    )


@user_router.message(F.text == kb.BTN_HELP, StateFilter("*"))
async def menu_help(message: Message, data: dict, is_admin_user: bool):
    await message.answer(texts.help_text(), reply_markup=kb.user_menu_kb(is_admin_user))


# ---------------------------------------------------------------- Konvertatsiya
async def _handle_media(message: Message, data: dict, file_obj, filename: str | None):
    cfg = _cfg(data)
    allowed, user = await _fresh_allowed(data, message.from_user.id)
    if not allowed:
        await message.answer(
            texts.locked_text(message.from_user.id), reply_markup=kb.locked_kb()
        )
        return

    if file_obj.file_size and file_obj.file_size > cfg.max_file_size_bytes:
        await message.answer(
            f"❌ Fayl hajmi juda katta. Limit: {cfg.max_file_size_bytes // (1024*1024)} MB."
        )
        return

    document_ext_ok = True
    if message.document:
        ext = Path(filename or "").suffix.lower()
        mime = (message.document.mime_type or "").lower()
        document_ext_ok = ext in ALLOWED_EXTENSIONS or mime.startswith("audio/") or mime in (
            "application/ogg", "video/mp4", "audio/mp4", "audio/x-flac",
        )
    if not document_ext_ok:
        await message.answer(
            "❌ Qo'llab-quvvatlanmaydigan fayl turi. MP3, WAV, FLAC, M4A, AAC, "
            "OGG, OPUS, WMA yoki MP4 audio yuboring."
        )
        return

    limiter = data["rate_limiter"]
    if not limiter.allow(message.from_user.id):
        await message.answer("⏳ Juda tez-tez so'rov yuboryapsiz. Biroz kuting.")
        return

    status = await message.answer("⏳ Musiqa konvertatsiya qilinmoqda...")
    bitrate = user.bitrate if user else 192
    try:
        stream = await data["bot"].download(file_obj)
        with tempfile.TemporaryDirectory(prefix="mp3in_") as td:
            in_path = Path(td) / _safe_input_name(filename or "audio")
            in_path.write_bytes(stream.read())
            async with converted_mp3(
                in_path,
                filename or "audio",
                bitrate_kbps=bitrate,
                max_duration_sec=cfg.max_duration_sec,
                timeout_sec=cfg.ffmpeg_timeout_sec,
                max_size_bytes=cfg.max_file_size_bytes,
            ) as out_path:
                await message.answer_document(
                    document=FSInputFile(out_path, filename=out_path.name),
                    caption="✅ Tayyor! MP3 faylingizni yuklab oling.",
                )
        async with _sf(data)() as session:
            db_user = await session.get(services.UserRecord, message.from_user.id)
            if db_user is not None:
                await services.increment_conversions(session, db_user)
                await session.commit()
        try:
            await status.delete()
        except TelegramAPIError:
            pass
    except ConversionError as exc:
        msgs = {
            "invalid_audio": "❌ Faylni o'qib bo'lmadi. Bu haqiqiy audio fayl emas yoki buzilgan.",
            "too_long": "❌ Audio juda uzun. Limitdan oshib ketdi.",
            "timeout": "❌ Konvertatsiya vaqti tugadi. Qisqaroq fayl yuboring.",
            "too_large": "❌ Fayl hajmi juda katta.",
            "ffmpeg_failed": "❌ Konvertatsiyada xato yuz berdi. Boshqa fayl yuboring.",
        }
        await message.answer(msgs.get(exc.code, "❌ Konvertatsiya xatosi."))
    except TelegramAPIError:
        log.exception("Telegram yuborish/converter xatosi")
        await message.answer("❌ Xato yuz berdi. Faylni qayta yuboring.")
    except Exception:
        log.exception("Kutilmagan konvertatsiya xatosi")
        await message.answer("❌ Kutilmagan xato. Faylni qayta yuboring.")


@user_router.message(F.audio)
async def got_audio(message: Message, data: dict):
    await _handle_media(message, data, message.audio, message.audio.file_name or "audio.mp3")


@user_router.message(F.voice)
async def got_voice(message: Message, data: dict):
    await _handle_media(message, data, message.voice, "voice.ogg")


@user_router.message(F.document)
async def got_document(message: Message, data: dict):
    await _handle_media(
        message, data, message.document, message.document.file_name or "audio"
    )

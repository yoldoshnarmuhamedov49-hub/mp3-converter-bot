from datetime import timedelta

import pytest

from app import services
from app.db import make_engine, make_session_factory
from app.models import UserRecord


async def test_ruksatsiz_konvertatsiya_qila_olmaydi(session_factory, admin_id, user_id):
    async with session_factory() as s:
        await services.upsert_user(s, user_id, "user", "Test")
        await s.commit()
        allowed, _ = await services.check_permission(s, user_id, admin_id)
    assert allowed is False


async def test_admin_id_orqali_ruksat_berish(session_factory, admin_id, user_id):
    async with session_factory() as s:
        await services.grant_access(s, admin_id, admin_id, user_id, days=30)
        await s.commit()
        allowed, user = await services.check_permission(s, user_id, admin_id)
    assert allowed is True
    assert user.is_allowed is True
    assert user.is_lifetime is False
    assert user.expires_at is not None
    delta = services._aware(user.expires_at) - services._aware(user.allowed_at)
    assert timedelta(days=29) < delta <= timedelta(days=30)


async def test_umrbod_ruksat(session_factory, admin_id, user_id):
    async with session_factory() as s:
        await services.grant_access(s, admin_id, admin_id, user_id, lifetime=True)
        await s.commit()
        allowed, user = await services.check_permission(s, user_id, admin_id)
    assert allowed is True
    assert user.is_lifetime is True
    assert user.expires_at is None


async def test_admin_bolmagan_odam_ruksat_bera_olmaydi(session_factory, admin_id, user_id):
    async with session_factory() as s:
        with pytest.raises(PermissionError):
            await services.grant_access(s, user_id, admin_id, user_id, days=30)
        with pytest.raises(PermissionError):
            await services.revoke_access(s, 12345, admin_id, user_id)
        await s.commit()
        allowed, _ = await services.check_permission(s, user_id, admin_id)
    assert allowed is False


async def test_ruksat_bekor_qilinganda_kirish_yopiladi(session_factory, admin_id, user_id):
    async with session_factory() as s:
        await services.grant_access(s, admin_id, admin_id, user_id, days=30)
        await s.commit()
        await services.revoke_access(s, admin_id, admin_id, user_id)
        await s.commit()
        allowed, _ = await services.check_permission(s, user_id, admin_id)
    assert allowed is False


async def test_muddat_tugaganda_kirish_yopiladi(session_factory, admin_id, user_id):
    async with session_factory() as s:
        user = await services.grant_access(s, admin_id, admin_id, user_id, days=1)
        user.expires_at = services.now_utc() - timedelta(seconds=1)
        await s.commit()
        allowed, user2 = await services.check_permission(s, user_id, admin_id)
    assert allowed is False
    assert user2.is_allowed is False  # bayroq ham tozalangan


async def test_admin_doim_foydalanadi(session_factory, admin_id):
    async with session_factory() as s:
        allowed, _ = await services.check_permission(s, admin_id, admin_id)
        assert allowed is True
        # admin satri revoke qilinsa ham foydalana oladi
        await services.revoke_access(s, admin_id, admin_id, admin_id)
        await s.commit()
        allowed2, _ = await services.check_permission(s, admin_id, admin_id)
    assert allowed2 is True


async def test_ruksat_qayta_ishga_tushgandan_keyin_saqlanadi(tmp_path, admin_id, user_id):
    db = tmp_path / "persist.db"
    url = f"sqlite+aiosqlite:///{db}"
    engine1 = make_engine(url)
    f1 = make_session_factory(engine1)
    from app.db import Base
    async with engine1.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with f1() as s:
        await services.grant_access(s, admin_id, admin_id, user_id, days=7)
        await s.commit()
    await engine1.dispose()

    engine2 = make_engine(url)
    f2 = make_session_factory(engine2)
    async with f2() as s:
        allowed, user = await services.check_permission(s, user_id, admin_id)
    await engine2.dispose()
    assert allowed is True
    assert user.bitrate == 192


async def test_username_ozgarsa_id_bo_yicha_saqlanadi(session_factory, admin_id, user_id):
    async with session_factory() as s:
        await services.grant_access(s, admin_id, admin_id, user_id, lifetime=True)
        await services.upsert_user(s, user_id, "new_username", "New Name")
        await s.commit()
        allowed, user = await services.check_permission(s, user_id, admin_id)
    assert allowed is True
    assert user.username == "new_username"


async def test_bitrate_tanlash_va_validatsiya(session_factory, admin_id, user_id):
    async with session_factory() as s:
        user = await services.grant_access(s, admin_id, admin_id, user_id, days=30)
        await services.set_bitrate(s, user, 320)
        await s.commit()
        assert user.bitrate == 320
        with pytest.raises(ValueError):
            await services.set_bitrate(s, user, 256)


async def test_ruxsat_sorovlari(session_factory, admin_id, user_id):
    async with session_factory() as s:
        req, created = await services.create_access_request(s, user_id, "u", "U")
        req2, created2 = await services.create_access_request(s, user_id, "u", "U")
        await s.commit()
    assert created is True
    assert created2 is False  # dublikat pending yaratilmaydi
    assert req.id == req2.id

    async with session_factory() as s:
        pending = await services.pending_requests(s)
        assert len(pending) == 1
        await services.decide_request(s, admin_id, admin_id, user_id, approve=True, days=7)
        await s.commit()
        allowed, _ = await services.check_permission(s, user_id, admin_id)
        pending2 = await services.pending_requests(s)
    assert allowed is True
    assert pending2 == []


async def test_soxta_admin_sorovni_tasdiqlay_olmaydi(session_factory, admin_id, user_id):
    async with session_factory() as s:
        await services.create_access_request(s, user_id, "u", "U")
        await s.commit()
        with pytest.raises(PermissionError):
            await services.decide_request(s, user_id, admin_id, user_id, approve=True, days=7)
        await s.commit()
        allowed, _ = await services.check_permission(s, user_id, admin_id)
    assert allowed is False


async def test_statistika_va_tolov_sozlamasi(session_factory, admin_id, user_id):
    async with session_factory() as s:
        await services.grant_access(s, admin_id, admin_id, user_id, days=30)
        user = await s.get(UserRecord, user_id)
        await services.increment_conversions(s, user)
        await services.set_setting(s, services.PAYMENT_KEY, "Karta: 0000")
        await s.commit()
        st = await services.stats(s, admin_id)
        pay = await services.get_payment_info(s)
    assert st["total_users"] == 1
    assert st["allowed"] == 1
    assert st["total_conversions"] == 1
    assert st["admin_actions"] >= 1
    assert pay == "Karta: 0000"


def test_rate_limiter():
    rl = services.RateLimiter(limit_per_minute=3, window_sec=60)
    assert rl.allow(1) is True
    assert rl.allow(1) is True
    assert rl.allow(1) is True
    assert rl.allow(1) is False
    assert rl.allow(2) is True  # boshqa userga ta'sir qilmaydi

# 🎵 Pullik MP3 Converter Telegram bot

Odamlar sizga pul tashlaydi → siz admin paneldan ularning Telegram ID sini
tasdiqlaysiz → shundan keyingina ular musiqani MP3 ga aylantira oladi.
Ruxsatni o'chirsangiz yoki muddat tugasa, kirish darhol yopiladi.

- **Texnologiyalar:** Python 3.12, aiogram 3, FFmpeg/ffprobe, PostgreSQL,
  SQLAlchemy 2 (async) + Alembic, Docker, Render.com (webhook + `/health`).
- **Barcha matnlar o'zbek tilida.**

---

## 1. Bot tokenini olish (BotFather)

1. Telegramda **@BotFather** ga yozing: `/mybots` → botingiz → **API Token**.
2. Yangi bot kerak bo'lsa: `/newbot` → nom va username (oxiri `bot` bilan tugashi kerak).
3. Tokenni hech kimga ko'rsatmang va gitga commit qilmang. Tokenni chatda
   ulashgan bo'lsangiz, BotFather → **API Token → Revoke** bilan yangilang.

## 2. ADMIN_ID ni aniqlash

Botga `/start` yuboring — yopiq rejimdagi xabarda sizning ID ingiz chiqadi:
`Sizning ID raqamingiz: 123456789`. Shu raqam — sizning `ADMIN_ID` ingiz.
(Admin huquqi faqat shu raqamga beriladi, usernamega emas.)

## 3. Environment variables

```bash
cp .env.example .env
```

`.env` ni to'ldiring:

| O'zgaruvchi | Nimaga kerak |
|---|---|
| `BOT_TOKEN` | BotFather tokeni |
| `ADMIN_ID` | Sizning Telegram ID ingiz (faqat siz /admin ishlata olasiz) |
| `DATABASE_URL` | PostgreSQL: `postgresql+asyncpg://user:pass@host:5432/db` (lokal test uchun SQLite: `sqlite+aiosqlite:///./bot.db`) |
| `WEBHOOK_SECRET` | Webhook sirli tokini (tasodifiy uzun satr) |
| `PUBLIC_BASE_URL` | Renderda kerak emas (avtomatik olinadi), lokal webhookda to'ldiring |
| `PAYMENT_INFO` | "To'lov haqida" tugmasidagi boshlang'ich matn (keyin admin paneldan o'zgartiriladi) |
| `BOT_MODE` | `auto` (URL bo'lsa webhook, bo'lmasa polling), `polling` yoki `webhook` |

`.env` fayli `.gitignore` da bor — gitga tushmaydi.

## 4. Lokal ishga tushirish (polling, SQLite bilan — PostgreSQL shart emas)

Talab: Python 3.12+, FFmpeg + ffprobe PATH da bo'lishi kerak.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m app.main
```

Bu rejimda bot polling bilan ishlaydi — webhook, HTTPS, server kerak emas.
Jadvallar avtomatik yaratiladi (`bot.db`). Botni to'xtatib/qayta yoshsangiz ham
SQLite faylida ruxsatlar saqlanadi.

## 5. Lokal PostgreSQL bilan (Docker Compose)

```bash
# .env da DATABASE_URL ni postgresql ga o'zgartiring yoki compose o'zi yozadi
docker compose up --build
```

`docker-compose.yml` Postgres 16 + bot (polling) ni ko'taradi.

## 6. Render.com ga deploy (GitHub orqali avtomatik)

1. Kodni GitHub repozitoriyaga joylang (`.env` va tokenlar **repozitoriyaga
   kirmasligi** kerak — `.gitignore` shuni kafolatlaydi).
2. Render Dashboard → **New → Blueprint** → GitHub repozitoriyani tanlang.
   `render.yaml` avtomatik o'qiladi: Docker web-servis + PostgreSQL bazasi yaratiladi.
3. So'ralgan maxfiy qiymatlarni kiriting (kodga yozilmaydi):
   - `BOT_TOKEN` — BotFather tokeni
   - `ADMIN_ID` — sizning ID ingiz
   - `PAYMENT_INFO` — to'lov matni (ixtiyoriy)
   - `WEBHOOK_SECRET` — avtomatik generatsiya qilinadi (`generateValue`)
4. Deploy tugagach bot webhook ni o'zi sozlaydi (`PUBLIC_BASE_URL` o'rniga
   Render `RENDER_EXTERNAL_URL` beradi). Xizmat har 60 soniyada
   `GET /health` ga tekshiriladi.
5. Keyingi git push — avtomatik qayta deploy.

> Eslatma: Render free plan ~15 daqiqa harakatsizlikdan keyin uxlab qoladi.
> PostgreSQL ma'lumotlari deploylarda saqlanadi — ruxsatlar yo'qolmaydi.

### Render uxlab qolmasligi (har 5 daqiqada uyg'otish)

Repozitoriyadagi `.github/workflows/keep-alive.yml` har 5 daqiqada
`GET /health` ga ping yuboradi — xizmat uyg'oq qoladi.

- Render URL ingiz boshqa bo'lsa: GitHub repo → Settings → Secrets and
  variables → Actions → *Variables* ga `HEALTH_URL=https://<sizning-servis>.onrender.com/health` qo'shing.
- GitHub cron ba'zan 10–15 daqiqa kechikishi mumkin. Ishonchliroq variant:
  [UptimeRobot](https://uptimerobot.com) da bepul hisob ochib, monitoring
  turi *HTTP(s)*, URL sifatida `/health` manzilini, interval **5 daqiqa** qilib qo'ying.
- Sokin rejim (spin-down) umuman bo'lmasligi uchun pullik plan — $7/oydan boshlanadi.
  Free plan + har 5 daqiqalik ping amalda yetarli (pingga Render sovuq start ~50s olishi mumkin).

Barcha menyu tugmalari Telegram ekranining **pastida** (reply klaviatura) chiqadi —
chat tepasida menyu bo'lmaydi. Botning `/` buyruqlar menyusi ham o'chirilgan.

Migraciyalar: ishga tushishda `RUN_MIGRATIONS=true` bo'lsa Alembic `upgrade head`
bajariladi. Qo'lda: `alembic upgrade head`.

## 7. Foydalanuvchi oqimi

1. Yangi odam `/start` bosadi → 🔒 xabar + uning ID si + tugmalar
   (💳 To'lov haqida · 📩 Ruxsat so'rash · 🔄 Ruxsatni tekshirish).
2. To'lov qiladi → "Ruxsat so'rash" bosadi → sizga (ADMIN_ID) uning ID si,
   username bilan xabar keladi: **✅ Tasdiqlash** / **❌ Rad etish**.
3. Siz muddat tanlaysiz: 7 / 30 / 90 kun, umrbod yoki maxsus kunlar soni.
4. U `/start` bossagina emas — har qanday xabarda ham ruxsat serverda
   tekshiriladi; ruxsat bo'lsa bot menyu ochadi, bo'lmasa audio qabul qilinmaydi.
5. Ruxsatli foydalanuvchi audio/fayl yuboradi → ⏳ → ✅ MP3 document keladi.

## 8. Admin panel (`/admin` — faqat ADMIN_ID)

- ➕ Foydalanuvchi qo'shish / 🔓 ID orqali ruxsat berish — ID yozasiz, muddat tanlaysiz
- 🔒 ID orqali ruxsatni o'chirish — ID yozasiz, tasdiqlash tugmasi chiqadi
- 📋 Ruxsat berilganlar ro'yxati (har birida o'chirish tugmasi)
- 📨 Ruxsat so'rovlari (tasdiqlash/rad etish)
- 🔎 ID orqali qidirish — holat, muddat, konvertatsiyalar, bitrate
- 📊 Statistika — foydalanuvchilar, faol ruxsatlar, so'rovlar, konvertatsiyalar
- 💳 To'lov ma'lumotlarini sozlash — yangi matn yuborasiz, bazaga saqlanadi
- ⏳ Ruxsat muddatini sozlash — standart muddat (7/30/90/umrbod) saqlanadi

Adminning o'zi doim botdan foydalana oladi (ruxsat shart emas).

## 9. Konvertatsiya sozlamalari va xavfsizlik

- Codec `libmp3lame`, bitrate **128/192/320 kbps CBR** (standart 192, foydalanuvchi tanlaydi),
  sample rate 44100 Hz, stereo, metadata/cover olib tashlanadi, ovoz
  balandlatilmaydi (bass/normalization yo'q).
- Formatlar: MP3, WAV, FLAC, M4A, AAC, OGG, OPUS, WMA, MP4 audio —
  haqiqiy format **ffprobe** bilan tekshiriladi (buzilgan fayl rad etiladi).
- Limitlar: fayl 20 MB, davomiylik 30 daqiqa (`MAX_FILE_SIZE_MB`, `MAX_DURATION_SEC`),
  FFmpeg timeout 300s, parallel ishlar 2 ta, rate-limit 5/min foydalanuvchi.
- FFmpeg `shell=True` siz, ro'yxat argumentlar bilan ishga tushadi.
- Vaqtinchalik fayllar har qanday holatda ham o'chiriladi.
- Internet URL yuklash funksiyasi yo'q — faqat Telegramdan yuborilgan fayllar.
- Soxta admin callback ishlamaydi: har bir admin tugmasi bosuvchining ID si
  `ADMIN_ID` ga tengligini tekshiradi.

## 10. Testlar

```bash
pip install -r requirements.txt
pytest -q
```

Testlar sun'iy audio (FFmpeg sine tone) yaratadi: WAV/FLAC → MP3 192k CBR,
44100 Hz, stereo chiqishi ffprobe bilan tekshiriladi; ruxsat/muddat/admin
mantiqlari SQLite bazada sinanadi (internetdan qo'shik yuklanmaydi).

## 11. Fayl tuzilishi

```
app/
  config.py       # env orqali sozlamalar
  db.py/models.py # SQLAlchemy modellar
  services.py     # ruxsatlar, so'rovlar, sozlamalar, rate-limit
  converter.py    # ffprobe + FFmpeg xavfsiz konvertatsiya
  keyboards.py    # inline tugmalar
  texts.py        # o'zbekcha matnlar
  middlewares.py  # har bir update'da ruxsat tekshiruvi
  handlers.py     # foydalanuvchi + admin handlerlari
  main.py         # polling / webhook (aiohttp) ishga tushirish
migrations/       # Alembic
tests/            # pytest testlari
Dockerfile        # python:3.12-slim + ffmpeg
render.yaml       # Render Blueprint (web + PostgreSQL)
docker-compose.yml
```

import os
import re
from dataclasses import dataclass

from dotenv import load_dotenv


def _normalize_db_url(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]
    return url


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_id: int
    database_url: str
    webhook_secret: str = ""
    public_base_url: str = ""
    port: int = 8000
    bot_mode: str = "auto"  # auto | polling | webhook
    payment_info: str = ""
    max_file_size_bytes: int = 20 * 1024 * 1024
    max_duration_sec: int = 1800
    ffmpeg_timeout_sec: int = 300
    max_parallel_conversions: int = 2
    rate_limit_per_minute: int = 5
    run_migrations: bool = True
    database_schema: str = ""  # bo'sh = public; masalan Renderda mavjud bazada alohida schema

    @property
    def effective_mode(self) -> str:
        if self.bot_mode in ("polling", "webhook"):
            return self.bot_mode
        return "webhook" if self.public_base_url else "polling"

    @property
    def webhook_url(self) -> str:
        return f"{self.public_base_url.rstrip('/')}/webhook"


def load_config() -> Config:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN environment variable topilmadi")
    admin_raw = os.getenv("ADMIN_ID", "").strip()
    if not admin_raw:
        raise RuntimeError("ADMIN_ID environment variable topilmadi")
    try:
        admin_id = int(admin_raw)
    except ValueError as exc:
        raise RuntimeError("ADMIN_ID butun son bo'lishi kerak") from exc

    public_base = os.getenv("PUBLIC_BASE_URL", "").strip() or os.getenv(
        "RENDER_EXTERNAL_URL", ""
    ).strip()

    mode = os.getenv("BOT_MODE", "auto").strip().lower()
    if mode not in ("auto", "polling", "webhook"):
        mode = "auto"

    return Config(
        bot_token=token,
        admin_id=admin_id,
        database_url=_normalize_db_url(
            os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./bot.db").strip()
        ),
        webhook_secret=os.getenv("WEBHOOK_SECRET", "").strip(),
        public_base_url=public_base,
        port=int(os.getenv("PORT", "8000")),
        bot_mode=mode,
        payment_info=os.getenv("PAYMENT_INFO", "").strip(),
        max_file_size_bytes=int(os.getenv("MAX_FILE_SIZE_MB", "20")) * 1024 * 1024,
        max_duration_sec=int(os.getenv("MAX_DURATION_SEC", "1800")),
        ffmpeg_timeout_sec=int(os.getenv("FFMPEG_TIMEOUT_SEC", "300")),
        max_parallel_conversions=max(1, int(os.getenv("MAX_PARALLEL_CONVERSIONS", "2"))),
        rate_limit_per_minute=max(1, int(os.getenv("RATE_LIMIT_PER_MINUTE", "5"))),
        run_migrations=os.getenv("RUN_MIGRATIONS", "true").strip().lower()
        not in ("false", "0", "no"),
        database_schema=(
            os.getenv("DB_SCHEMA", "").strip()
            if re.fullmatch(r"[a-z_][a-z0-9_]*", os.getenv("DB_SCHEMA", "").strip())
            else ""
        ),
    )

"""FFmpeg/ffprobe orqali xavfsiz MP3 konvertatsiya.

- subprocess shellsiz (create_subprocess_exec) ishga tushiriladi
- parallel jarayonlar semaphore bilan cheklangan, timeout bor
- metadata va cover (video stream) olib tashlanadi
- ovoz balandlatilmaydi, bass/normalization ishlatilmaydi (asosiy ovoz saqlanadi)
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

log = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {
    ".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".mp4",
}
# ffprobe format_name lardan qabul qilinadiganlar (mp4 audio ham shu yerga kiradi)
ALLOWED_FORMAT_MARKERS = {
    "mp3", "wav", "flac", "mov", "mp4", "m4a", "aac", "ogg", "opus", "asf",
    "wma", "matroska",
}
_semaphore: asyncio.Semaphore | None = None
_semaphore_limit = 2


def configure(max_parallel: int = 2) -> None:
    global _semaphore, _semaphore_limit
    _semaphore_limit = max(1, max_parallel)
    _semaphore = asyncio.Semaphore(_semaphore_limit)


def _sem() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(_semaphore_limit)
    return _semaphore


class ConversionError(Exception):
    """Kod bilan: invalid_audio | too_long | timeout | ffmpeg_failed | too_large"""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


def sanitize_filename(name: str | None, fallback: str = "audio") -> str:
    base = Path(name or "").name  # path traversal ni kesadi
    base = re.sub(r"[^A-Za-z0-9._\- ]+", "_", base).strip("._ ") or fallback
    stem = Path(base).stem[:80] or fallback
    return f"{stem}.mp3"


def _safe_input_name(name: str | None) -> str:
    base = Path(name or "audio").name
    base = re.sub(r"[^A-Za-z0-9._\- ]+", "_", base).strip("._ ") or "audio"
    if Path(base).suffix.lower() not in ALLOWED_EXTENSIONS:
        base += ".bin"
    return base[:120]


async def _run(cmd: list[str], timeout: float) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        try:
            await asyncio.wait_for(proc.communicate(), timeout=5)
        except Exception:
            pass
        raise ConversionError("timeout", "FFmpeg timeout") from None
    return proc.returncode or 0, (stderr or b"").decode("utf-8", "ignore")[-4000:]


async def probe_audio(path: str | Path, max_duration_sec: int = 1800) -> dict:
    """ffprobe: haqiqiy audio stream va davomiylikni tekshiradi."""
    if not shutil.which("ffprobe"):
        raise ConversionError("ffmpeg_failed", "ffprobe topilmadi")
    proc_out = await _probe_stdout(str(path))
    try:
        data = json.loads(proc_out)
    except Exception:
        raise ConversionError("invalid_audio", "ffprobe chiqishini o'qib bo'lmadi") from None
    streams = data.get("streams") or []
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if not audio:
        raise ConversionError("invalid_audio", "Audio stream topilmadi")
    fmt = (data.get("format") or {}).get("format_name", "")
    markers = {m.strip() for m in fmt.split(",")}
    ext_ok = Path(str(path)).suffix.lower() in ALLOWED_EXTENSIONS
    if not (markers & ALLOWED_FORMAT_MARKERS) and not ext_ok:
        raise ConversionError("invalid_audio", f"Qo'llab-quvvatlanmaydigan format: {fmt}")
    dur_raw = (data.get("format") or {}).get("duration") or audio[0].get("duration")
    try:
        duration = float(dur_raw) if dur_raw is not None else 0.0
    except (TypeError, ValueError):
        duration = 0.0
    if duration > max_duration_sec:
        raise ConversionError("too_long", f"Davomiylik {duration:.0f}s limitdan oshdi")
    return {"duration": duration, "format": fmt, "audio_stream": audio[0]}


async def _probe_stdout(path: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", path,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
    except asyncio.TimeoutError:
        proc.kill()
        raise ConversionError("timeout", "ffprobe timeout") from None
    return out.decode("utf-8", "ignore")


async def _convert(
    input_path: Path, output_path: Path, bitrate_kbps: int, timeout: float
) -> None:
    if bitrate_kbps not in (128, 192, 320):
        raise ConversionError("ffmpeg_failed", "Noto'g'ri bitrate")
    cmd = [
        "ffmpeg", "-nostdin", "-y",
        "-i", str(input_path),
        "-vn",                      # cover/video streamni tashlab ketamiz
        "-map_metadata", "-1",      # keraksiz metadata'ni o'chiramiz
        "-codec:a", "libmp3lame",
        "-b:a", f"{bitrate_kbps}k",  # CBR (libmp3lame standart rejimi)
        "-ar", "44100",
        "-ac", "2",
        "-id3v2_version", "3",
        str(output_path),
    ]
    code, stderr = await _run(cmd, timeout=timeout)
    if code != 0 or not output_path.exists() or output_path.stat().st_size == 0:
        log.warning("ffmpeg xato (code=%s): %s", code, stderr[-500:])
        raise ConversionError("ffmpeg_failed", "FFmpeg konvertatsiyada xato")


@asynccontextmanager
async def converted_mp3(
    input_path: str | Path,
    original_filename: str | None,
    bitrate_kbps: int = 192,
    *,
    max_duration_sec: int = 1800,
    timeout_sec: int = 300,
    max_size_bytes: int = 20 * 1024 * 1024,
):
    """Vaqtinchalik papkada konvertatsiya; chiqishda papka har doim o'chiriladi."""
    src = Path(input_path)
    if src.exists() and src.stat().st_size > max_size_bytes:
        raise ConversionError("too_large", "Fayl hajmi limitdan katta")
    await probe_audio(src, max_duration_sec=max_duration_sec)
    with tempfile.TemporaryDirectory(prefix="mp3conv_") as tmp:
        out = Path(tmp) / sanitize_filename(original_filename)
        async with _sem():
            await _convert(src, out, bitrate_kbps, timeout=float(timeout_sec))
        yield out

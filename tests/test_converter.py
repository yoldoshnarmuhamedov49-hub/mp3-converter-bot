import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.converter import (
    ConversionError,
    converted_mp3,
    probe_audio,
    sanitize_filename,
)

pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="ffmpeg/ffprobe yo'q",
)


def _make_tone(path: Path, fmt_args: list[str], seconds: int = 2):
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-nostdin", "-y", "-f", "lavfi",
        "-i", f"sine=frequency=440:duration={seconds}",
        "-ar", "44100",
    ] + fmt_args + [str(path)]
    subprocess.run(cmd, check=True, capture_output=True)


def _probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(out)


async def test_wav_192k_cbr_44100_stereo(tmp_path):
    src = tmp_path / "tone.wav"
    _make_tone(src, ["-ac", "1"])  # mono kirish — chiqish stereo bo'lishi kerak
    async with converted_mp3(src, "tone.wav", bitrate_kbps=192) as out:
        assert out.exists()
        data = _probe(out)
        audio = [s for s in data["streams"] if s["codec_type"] == "audio"][0]
        assert audio["codec_name"] == "mp3"
        assert int(audio["sample_rate"]) == 44100
        assert int(audio["channels"]) == 2
        bitrate = int(audio.get("bit_rate") or data["format"].get("bit_rate") or 0)
        assert 160_000 <= bitrate <= 220_000, bitrate
        out_path = out
    assert not out_path.exists()  # vaqtinchalik fayl o'chirildi


async def test_flac_128k(tmp_path):
    wav = tmp_path / "tone.wav"
    _make_tone(wav, ["-ac", "2"])
    flac = tmp_path / "tone.flac"
    subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-i", str(wav), str(flac)],
        check=True, capture_output=True,
    )
    async with converted_mp3(flac, "My Song!.flac", bitrate_kbps=128) as out:
        data = _probe(out)
        audio = [s for s in data["streams"] if s["codec_type"] == "audio"][0]
        assert audio["codec_name"] == "mp3"
        bitrate = int(audio.get("bit_rate") or data["format"].get("bit_rate") or 0)
        assert 100_000 <= bitrate <= 160_000, bitrate
        assert out.name == "My Song_.mp3"


async def test_buzilgan_fayl_rad_etiladi(tmp_path):
    bad = tmp_path / "broken.wav"
    bad.write_bytes(b"this is not audio at all" * 100)
    with pytest.raises(ConversionError) as exc:
        await probe_audio(bad)
    assert exc.value.code == "invalid_audio"


async def test_audio_bolmagan_fayl_rad_etiladi(tmp_path):
    txt = tmp_path / "note.wav"
    txt.write_text("hello")
    with pytest.raises(ConversionError):
        async with converted_mp3(txt, "note.wav"):
            pass


def test_fayl_nomi_tozalash():
    assert sanitize_filename("../../etc/passwd.mp3") == "passwd.mp3"
    assert sanitize_filename("a/b/c.wav") == "c.mp3"
    assert sanitize_filename(None) == "audio.mp3"
    assert "/" not in sanitize_filename("x/y/z.flac")
    assert "\\" not in sanitize_filename("x\\y\\z.flac")

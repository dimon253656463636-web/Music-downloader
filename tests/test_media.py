"""FFmpeg и ffprobe: конвертация, теги, обложки и имена файлов."""

import pytest

from musicbot.errors import BotError
from musicbot.media import THUMBNAIL_MAX_BYTES, Media, safe_filename

from .conftest import make_audio, make_image, needs_ffmpeg


def test_safe_filename():
    """File name is 'Artist - Title.mp3', without forbidden characters, max 100 chars."""
    assert safe_filename("AC/DC", 'Back: In "Black"?') == "AC_DC - Back_ In _Black__.mp3"
    assert safe_filename(None, None) == "audio.mp3"
    assert safe_filename(None, "  Title  ") == "Title.mp3"
    long = safe_filename("A" * 80, "B" * 80)
    assert len(long) == 100 and long.endswith(".mp3")


@needs_ffmpeg
async def test_probe_and_convert(tmp_path):
    """WAV is recognised as audio and converted to MP3."""
    media = Media(timeout_s=60)
    wav = make_audio(tmp_path / "in.wav", seconds=2)
    probe = await media.probe(wav)
    assert not probe.is_mp3
    assert probe.duration == pytest.approx(2, abs=0.1)

    out = tmp_path / "out.mp3"
    await media.to_mp3(wav, out, "192k", {"title": "Тест", "artist": "Исполнитель"})
    result = await media.probe(out)
    assert result.is_mp3


@needs_ffmpeg
@pytest.mark.parametrize(
    "name,codec",
    [
        pytest.param("in.opus", ("-c:a", "libopus"), id="opus"),
        pytest.param("in.flac", (), id="flac"),
        pytest.param("in.ogg", ("-c:a", "libvorbis"), id="ogg"),
        pytest.param("in.m4a", (), id="m4a"),
    ],
)
async def test_other_formats_converted(tmp_path, name, codec):
    """Other audio formats are converted to MP3."""
    media = Media(timeout_s=60)
    src = make_audio(tmp_path / name, seconds=1, codec_args=codec)
    assert not (await media.probe(src)).is_mp3
    out = tmp_path / "out.mp3"
    await media.to_mp3(src, out, "192k", {"title": "T", "artist": None})
    assert (await media.probe(out)).is_mp3


@needs_ffmpeg
async def test_retag_mp3_with_cover(tmp_path):
    """MP3 gets tags and a cover without re-encoding."""
    media = Media(timeout_s=60)
    mp3 = make_audio(tmp_path / "in.mp3", seconds=1)
    image = make_image(tmp_path / "img.png")
    cover = tmp_path / "cover.jpg"
    assert await media.make_thumbnail(image, cover)
    assert cover.stat().st_size <= THUMBNAIL_MAX_BYTES
    out = tmp_path / "out.mp3"
    await media.retag_mp3(mp3, out, {"title": "T", "artist": "A"}, cover)
    assert (await media.probe(out)).is_mp3


@needs_ffmpeg
async def test_probe_rejects_non_audio(tmp_path):
    """Web page and picture are not accepted as audio."""
    page = tmp_path / "page.mp3"
    page.write_text("<html><body>not audio</body></html>")
    with pytest.raises(BotError) as err:
        await Media(timeout_s=60).probe(page)
    assert err.value.code == "E-FMT"
    image = make_image(tmp_path / "img.png", "64x64")
    with pytest.raises(BotError):
        await Media(timeout_s=60).probe(image)

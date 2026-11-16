import pytest

from musicbot.errors import BotError
from musicbot.media import THUMBNAIL_MAX_BYTES, Media, safe_filename

from .conftest import make_audio, make_image, needs_ffmpeg


def test_safe_filename():
    assert safe_filename("AC/DC", 'Back: In "Black"?') == "AC_DC - Back_ In _Black__.mp3"
    assert safe_filename(None, None) == "audio.mp3"
    assert safe_filename(None, "  Title  ") == "Title.mp3"
    long = safe_filename("A" * 80, "B" * 80)
    assert len(long) == 100 and long.endswith(".mp3")


@needs_ffmpeg
async def test_probe_and_convert(tmp_path):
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
@pytest.mark.parametrize("name,codec", [("in.opus", ("-c:a", "libopus")), ("in.flac", ()), ("in.ogg", ("-c:a", "libvorbis")), ("in.m4a", ())])
async def test_other_formats_converted(tmp_path, name, codec):
    media = Media(timeout_s=60)
    src = make_audio(tmp_path / name, seconds=1, codec_args=codec)
    assert not (await media.probe(src)).is_mp3
    out = tmp_path / "out.mp3"
    await media.to_mp3(src, out, "192k", {"title": "T", "artist": None})
    assert (await media.probe(out)).is_mp3


@needs_ffmpeg
async def test_retag_mp3_with_cover(tmp_path):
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
    page = tmp_path / "page.mp3"
    page.write_text("<html><body>not audio</body></html>")
    with pytest.raises(BotError) as err:
        await Media(timeout_s=60).probe(page)
    assert err.value.code == "E-FMT"
    image = make_image(tmp_path / "img.png", "64x64")
    with pytest.raises(BotError):
        await Media(timeout_s=60).probe(image)

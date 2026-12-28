"""FFmpeg и ffprobe: конвертация, теги, обложки и имена файлов."""

import asyncio
import subprocess

import pytest

from musicbot.errors import BotError
from musicbot.media import THUMBNAIL_MAX_BYTES, Media, safe_filename

from .conftest import make_audio, make_image, needs_ffmpeg


@pytest.mark.unit
def test_safe_filename():
    """Название с запрещёнными знаками или без тегов → безопасное имя MP3 длиной до 100 символов"""
    assert safe_filename("AC/DC", 'Back: In "Black"?') == "AC_DC - Back_ In _Black__.mp3"
    assert safe_filename(None, None) == "audio.mp3"
    assert safe_filename(None, "  Title  ") == "Title.mp3"
    long = safe_filename("A" * 80, "B" * 80)
    assert len(long) == 100 and long.endswith(".mp3")


@pytest.mark.unit
async def test_media_concurrency_and_interruption(tmp_path, monkeypatch):
    """Два медиапроцесса и прерывание первого → инструменты работают по одному, второй получает освободившееся место"""
    media = Media()
    calls = []
    started = asyncio.Event()

    async def run(args, timeout_s):
        """Блокирует первую конвертацию до прерывания, затем имитирует успешную проверку."""
        calls.append(args)
        if len(calls) == 1:
            started.set()
            await asyncio.Event().wait()
        return 0, b'{"streams":[{"codec_type":"audio","codec_name":"mp3"}],"format":{"format_name":"mp3"}}', b""

    monkeypatch.setattr("musicbot.media.run_tool", run)
    src, dst = tmp_path / "source", tmp_path / "out.mp3"
    active = asyncio.create_task(media.to_mp3(src, dst, "192k", {}))
    await asyncio.wait_for(started.wait(), 2)
    waiting = asyncio.create_task(media.retag_mp3(src, dst, {}))
    probe = asyncio.create_task(media.probe(src))
    await asyncio.sleep(0)
    assert len(calls) == 1
    waiting.cancel()
    active.cancel()
    await asyncio.gather(active, waiting, return_exceptions=True)
    assert (await asyncio.wait_for(probe, 2)).is_mp3
    assert [args[0] for args in calls] == ["ffmpeg", "ffprobe"]


@pytest.mark.integration
@needs_ffmpeg
async def test_audio_matches_default_threading(tmp_path):
    """Ограничение нагрузки на процессор → полученный звук совпадает с эталоном побайтно"""
    src = make_audio(tmp_path / "in.flac", seconds=2, codec_args=("-ac", "2"))
    reference = tmp_path / "reference.mp3"
    out = tmp_path / "out.mp3"
    subprocess.run([
        "ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(src), "-map", "0:a:0",
        "-c:a", "libmp3lame", "-b:a", "192k", "-map_metadata", "-1", "-id3v2_version", "3",
        "-metadata", "title=Stereo", "-f", "mp3", str(reference),
    ], check=True, timeout=30)
    await Media().to_mp3(src, out, "192k", {"title": "Stereo"})
    assert out.read_bytes() == reference.read_bytes()


@pytest.mark.integration
@needs_ffmpeg
async def test_probe_and_convert(tmp_path):
    """Короткое тестовое аудио → распознана длительность около 2 с, результат в формате MP3"""
    media = Media(timeout_s=60)
    wav = make_audio(tmp_path / "in.wav", seconds=2)
    probe = await media.probe(wav)
    assert not probe.is_mp3
    assert probe.duration == pytest.approx(2, abs=0.1)

    out = tmp_path / "out.mp3"
    await media.to_mp3(wav, out, "192k", {"title": "Тест", "artist": "Исполнитель"})
    result = await media.probe(out)
    assert result.is_mp3


@pytest.mark.integration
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
    """Тестовый файл {name} → после конвертации анализатор подтверждает формат MP3"""
    media = Media(timeout_s=60)
    src = make_audio(tmp_path / name, seconds=1, codec_args=codec)
    assert not (await media.probe(src)).is_mp3
    out = tmp_path / "out.mp3"
    await media.to_mp3(src, out, "192k", {"title": "T", "artist": None})
    assert (await media.probe(out)).is_mp3


@pytest.mark.integration
@needs_ffmpeg
async def test_retag_mp3_with_cover(tmp_path):
    """Запись тегов и обложки в MP3 → звуковые данные сохранены без перекодирования"""
    media = Media(timeout_s=60)
    mp3 = make_audio(tmp_path / "in.mp3", seconds=1)
    image = make_image(tmp_path / "img.png")
    cover = tmp_path / "cover.jpg"
    assert await media.make_thumbnail(image, cover)
    assert cover.stat().st_size <= THUMBNAIL_MAX_BYTES
    out = tmp_path / "out.mp3"
    await media.retag_mp3(mp3, out, {"title": "T", "artist": "A"}, cover)
    assert (await media.probe(out)).is_mp3

    def audio_packets(path):
        return subprocess.check_output([
            "ffmpeg", "-loglevel", "error", "-i", str(path), "-map", "0:a:0", "-c:a", "copy", "-f", "md5", "-"
        ])

    assert audio_packets(out) == audio_packets(mp3)


@pytest.mark.integration
@needs_ffmpeg
async def test_probe_rejects_non_audio(tmp_path):
    """Файл без аудио → анализатор возвращает ошибку формата (E-FMT)"""
    page = tmp_path / "page.mp3"
    page.write_text("<html><body>not audio</body></html>")
    with pytest.raises(BotError) as err:
        await Media(timeout_s=60).probe(page)
    assert err.value.code == "E-FMT"
    image = make_image(tmp_path / "img.png", "64x64")
    with pytest.raises(BotError):
        await Media(timeout_s=60).probe(image)

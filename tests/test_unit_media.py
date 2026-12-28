"""Проверка контрактов медиапроцессов, кодеков и источников без запуска программ."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from yarl import URL

from musicbot import media, urlcheck
from musicbot.config import ConfigError, Settings, load_settings
from musicbot.errors import BotError
from musicbot.sources import registry
from musicbot.sources.direct import DirectLinkAdapter
from tests.scenarios import case

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "exception",
    [
        case("Утилита завершилась штатно → результат получен без принудительной остановки", None),
        case(
            "Время работы утилиты истекло → процесс остановлен, завершение подтверждено",
            asyncio.TimeoutError(),
        ),
        case(
            "Операция прервана → процесс остановлен, исключение передано вызывающему коду",
            asyncio.CancelledError(),
        ),
    ],
)
async def test_reap_media_process(monkeypatch, exception):
    child = Mock(returncode=None)
    child.communicate = AsyncMock(return_value=(b"ok", b""), side_effect=exception)
    child.wait = AsyncMock()
    create = AsyncMock(return_value=child)
    monkeypatch.setattr(media.asyncio, "create_subprocess_exec", create)
    if exception:
        with pytest.raises(type(exception)):
            await media.run_tool(["encoder", "long file.wav"], 1)
        child.kill.assert_called_once()
        child.wait.assert_awaited_once()
    else:
        assert await media.run_tool(["encoder", "long file.wav"], 1) == (0, b"ok", b"")
        child.kill.assert_not_called()
    assert create.await_args.args == ("encoder", "long file.wav")


@pytest.mark.parametrize(
    "output,expected",
    [
        case("Анализатор завершился с кодом 1 → файл отклонён ({expected})", (1, b"", b"bad"), "E-FMT"),
        case("Анализатор вернул повреждённые данные → файл отклонён ({expected})", (0, b"bad", b""), "E-FMT"),
        case(
            "В ответе анализатора нет аудиопотока → неподходящий формат ({expected})",
            (0, b"{}", b""),
            "E-FMT",
        ),
        case("Анализатор не удалось запустить → ошибка обработки ({expected})", OSError(), "E-CV-FAIL"),
        case("Истекло время анализа → файл отклонён ({expected})", asyncio.TimeoutError(), "E-FMT"),
    ],
)
async def test_bad_probe(monkeypatch, tmp_path, output, expected):
    run = AsyncMock(side_effect=[output])
    monkeypatch.setattr(media, "run_tool", run)
    with pytest.raises(BotError) as err:
        await media.Media().probe(tmp_path / "input")
    assert err.value.code == expected
    assert run.await_args.args[1] == 60


async def test_probe_duration_fallback_and_retag(monkeypatch, tmp_path):
    """Неизвестная длительность и ошибка обложки → время взято из аудио, теги записаны без перекодирования"""
    info = {
        "streams": [{"codec_type": "audio", "codec_name": "mp3", "duration": "13.7"}],
        "format": {"format_name": "mp3", "duration": "N/A"},
    }
    run = AsyncMock(side_effect=[(0, json.dumps(info).encode(), b""), (1, b"", b"cover"), (0, b"", b"")])
    monkeypatch.setattr(media, "run_tool", run)
    monkeypatch.setattr(media.shutil, "which", lambda name: name)
    tool = media.Media()
    assert tool.available()
    src, out, art = (tmp_path / name for name in ("i", "o", "c"))
    result = await tool.probe(src)
    assert result.is_mp3 and result.duration == 13.7
    await tool.retag_mp3(src, out, {"artist": None, "title": "Song"}, art)
    with_art, without = [c.args[0] for c in run.await_args_list[1:]]
    assert str(art) in with_art and str(art) not in without
    assert without[without.index("-c:a") + 1] == "copy" and "title=Song" in without


@pytest.mark.parametrize(
    "error",
    [
        case("FFmpeg не запускается → одна попытка при 192 кбит/с и сообщение об ошибке", OSError()),
        case(
            "Время конвертации истекло → ошибка без повторов с пониженным битрейтом", asyncio.TimeoutError()
        ),
        case(
            "FFmpeg завершился с кодом 3 → ошибка без снижения битрейта 192 кбит/с",
            (3, b"", b"conversion error"),
        ),
    ],
)
async def test_conversion_failure_preserves_bitrate(monkeypatch, tmp_path, error):
    run = AsyncMock(side_effect=[error])
    monkeypatch.setattr(media, "run_tool", run)
    with pytest.raises(BotError) as caught:
        await media.Media().to_mp3(tmp_path / "i", tmp_path / "o", "192k", {})
    assert caught.value.code == "E-CV-FAIL"
    args = run.await_args.args[0]
    assert args[args.index("-b:a") + 1] == "192k" and run.await_count == 1


@pytest.mark.parametrize(
    "delta",
    [
        case("Обложка на байт меньше лимита → сохранена с первой попытки", -1),
        case("Обложка ровно на пределе размера → сохранена с первой попытки", 0),
        case("Обложка превышает лимит на байт → удалена после четырёх попыток уменьшения", 1),
    ],
)
async def test_thumbnail_exact_size(tmp_path, delta):
    art = tmp_path / "thumb.jpg"
    art.write_bytes(b"a" * (media.THUMBNAIL_MAX_BYTES + delta))
    tool = media.Media()
    tool._ffmpeg_run = AsyncMock()
    assert await tool.make_thumbnail(tmp_path / "input", art) == (delta <= 0)
    assert art.exists() == (delta <= 0)
    assert tool._ffmpeg_run.await_count == (1 if delta <= 0 else 4)


def test_registry_discovery_without_external_sources(monkeypatch):
    """Поиск источников → только включённый обработчик принимает подходящую ссылку"""
    enabled = Mock(spec=registry.SourceAdapter, priority=2)
    enabled.name = "enabled"
    enabled.setup.return_value = True
    disabled = Mock(spec=registry.SourceAdapter)
    disabled.setup.return_value = False
    adapters = {"test": enabled, "other": disabled, "empty": None}
    monkeypatch.setattr(
        registry.pkgutil,
        "iter_modules",
        lambda _: [SimpleNamespace(name=n) for n in ["_private", "base", *adapters]],
    )
    load = lambda n: SimpleNamespace(adapter=adapters[n.rsplit(".", 1)[1]])
    monkeypatch.setattr(registry, "importlib", SimpleNamespace(import_module=load))
    reg = registry.SourceRegistry.discover(Settings())
    assert reg.adapters == [enabled]
    enabled.matches.return_value = True
    assert reg.match(URL("https://a.example")) is enabled
    enabled.matches.return_value = False
    assert reg.match(URL("https://a.example")) is None


async def test_direct_names_and_classification():
    """Прямая ссылка на FLAC → определены исполнитель и название, неизвестный источник отклонён"""
    adapter = DirectLinkAdapter()
    addr = URL("https://audio.example/Band%20-%20Song.FLAC")
    assert adapter.matches(addr)
    info = await adapter.resolve(addr, None)
    assert (info.artist, info.title, info.url) == ("Band", "Song", str(addr))
    select = Mock()
    select.match.return_value = None
    with pytest.raises(BotError) as err:
        urlcheck.classify(str(addr), registry=select, banned=[], streaming=[])
    assert err.value.code == "E-SRC-UNSUPPORTED"


@pytest.mark.parametrize(
    "bad",
    [
        case("Незавершённая строка «{bad}» → настройки отклонены из-за ошибки синтаксиса", "malformed ="),
        case("Ноль исполнителей ({bad}) → настройки отклонены, требуется хотя бы один", "workers = 0"),
        case("Отрицательная длина очереди ({bad}) → настройки отклонены, минимум 1", "queue_max = -1"),
        case("Неизвестный параметр {bad} → настройки отклонены", "extra=1"),
        case("Число вместо списка доменов ({bad}) → настройки отклонены", "streaming_blocklist = 1"),
        case("Текст вместо числа исполнителей ({bad}) → настройки отклонены", 'workers = "many"'),
    ],
)
def test_invalid_config(tmp_path, bad):
    cfg = tmp_path / "config.toml"
    cfg.write_text(bad, encoding="utf8")
    with pytest.raises(ConfigError):
        load_settings(cfg, tmp_path / "no.env", environ={"BOT_TOKEN": "test"})


def test_types_and_precedence(tmp_path):
    """Настройки из окружения и файла → приоритет и типы значений сохранены"""
    env = tmp_path / ".env"
    env.write_text('# ignore\n\nNO_EQUAL\nWORKERS="3"\nBOT_TOKEN=demo\n', encoding="utf8")
    settings = load_settings(
        tmp_path / "none",
        env,
        environ={"STREAMING_BLOCKLIST": "A.Example, b.example", "DATA_DIR": str(tmp_path)},
    )
    assert settings.data_dir == tmp_path and settings.workers == 3
    assert settings.streaming_blocklist == ("a.example", "b.example")
    assert settings.max_source_bytes == 200 * 1024 * 1024

"""Нестандартные ответы адаптеров, проверка адреса и переносимость запуска."""

import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from yarl import URL

from musicbot import instance
from musicbot.config import Settings
from musicbot.errors import BotError
from musicbot.i18n import I18n
from musicbot.sources.jamendo import JamendoAdapter
from musicbot.sources.wikimedia import (
    WikimediaCommonsAdapter,
    _plain,
    file_name_from_url,
)
from musicbot.urlcheck import check_url_syntax, is_public_ip, normalize_domain
from tests.scenarios import case

pytestmark = pytest.mark.unit


def test_posix_lock_is_nonblocking_and_release_idempotent(tmp_path, monkeypatch):
    """Имитация занятого файла в POSIX → отказ без ожидания, повторное освобождение безопасно"""
    flock = Mock(side_effect=[OSError("busy"), None])
    monkeypatch.setitem(sys.modules, "fcntl", SimpleNamespace(flock=flock, LOCK_EX=2, LOCK_NB=4))
    monkeypatch.setattr(instance, "os", SimpleNamespace(name="posix"))
    guard = instance.SingleInstance(tmp_path / "local.lock")
    assert not guard.acquire()
    guard.release()
    assert guard.acquire()
    try:
        assert [c.args[1] for c in flock.call_args_list] == [6, 6]
    finally:
        guard.release()
        guard.release()


def test_missing_translation_stops_startup(tmp_path):
    """Отсутствует основной перевод → запуск остановлен с указанием файла"""
    with pytest.raises(RuntimeError, match="toml"):
        I18n(tmp_path)


@pytest.mark.parametrize(
    "reply",
    [
        case("Jamendo вернул список вместо объекта → ошибка ответа источника (E-DL-FAIL)", []),
        case(
            "Jamendo вернул неверные заголовки → ошибка ответа источника (E-DL-FAIL)",
            {"headers": "invalid"},
        ),
        case(
            "Jamendo вернул текст вместо списка треков → ошибка ответа источника (E-DL-FAIL)",
            {"headers": {"status": "success"}, "results": "bad"},
        ),
    ],
)
async def test_invalid_response_is_not_a_missing_track(reply):
    adapter = JamendoAdapter()
    adapter.setup(Settings(jamendo_client_id="example"))
    http = AsyncMock()
    http.get_json.return_value = reply
    with pytest.raises(BotError) as error:
        await adapter.resolve(URL("https://www.jamendo.com/track/42"), http)
    assert error.value.code == "E-DL-FAIL"
    http.get_json.assert_awaited_once()


@pytest.mark.parametrize(
    "adapter",
    [
        case("Чужая ссылка у обработчика Jamendo → отказ без обращения к API", JamendoAdapter()),
        case("Чужая ссылка у обработчика Commons → отказ без обращения к API", WikimediaCommonsAdapter()),
    ],
)
async def test_unrelated_page_never_calls_source_api(adapter):
    http = AsyncMock()
    with pytest.raises(BotError) as error:
        await adapter.resolve(URL("https://example.org/info"), http)
    assert error.value.code == "E-SRC-UNSUPPORTED"
    http.get_json.assert_not_awaited()


def test_commons_rejects_unrelated_pages_and_normalizes_metadata():
    """Справочная страница Commons и разметка в метаданных → страница исключена, текст очищен"""
    assert file_name_from_url(URL("https://commons.wikimedia.org/help")) is None
    assert _plain("A &amp; <b>B</b>") == "A & B"
    assert _plain({"value": ""}) is None


@pytest.mark.parametrize(
    "raw",
    [
        case(
            "Нет имени сайта в ссылке → отказ из-за некорректного адреса (E-URL-INVALID)",
            "https:///empty.mp3",
        ),
        case(
            "Слово вместо номера порта → ссылка отклонена (E-URL-INVALID)",
            "https://files.example:bogus/f.wav",
        ),
        case("В адресе не закрыта квадратная скобка → ссылка отклонена (E-URL-INVALID)", "http://[broken/"),
    ],
)
def test_malformed_authority(raw):
    with pytest.raises(BotError) as error:
        check_url_syntax(raw)
    assert error.value.code == "E-URL-INVALID"


def test_literal_address_validation_is_offline():
    """Некорректный домен, специальный IPv6 и публичный IPv4 → разрешён только публичный адрес"""
    assert not is_public_ip("2001:0000:4136:e378:8000:63bf:3fff:fdd2")
    assert normalize_domain("http://[broken/") is None
    assert check_url_syntax("https://1.1.1.1/test.mp3").host == "1.1.1.1"

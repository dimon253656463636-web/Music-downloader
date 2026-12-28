"""Границы HTTP и Telegram без сокетов, реальных сообщений и пауз."""

import asyncio
from unittest.mock import AsyncMock, Mock, call

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.methods import GetMe
from yarl import URL

from musicbot import net, tg
from musicbot.errors import BotError
from tests.scenarios import case

pytestmark = pytest.mark.unit
URL1 = "https://test.example/file.mp3"


def response(status=200, body=b"1234", mime="audio/mpeg", location=None, size=None):
    async def chunks(chunk_size):
        assert chunk_size > 0
        yield body[:2]
        yield body[2:]

    reply = Mock(status=status, headers={"Content-Type": mime}, content_length=size)
    if location:
        reply.headers["Location"] = location
    reply.content.iter_chunked = chunks
    return reply


@pytest.fixture
async def client(monkeypatch):
    resolver = AsyncMock()
    session = AsyncMock()
    connector = Mock()
    monkeypatch.setattr(net.aiohttp, "TCPConnector", connector)
    start = Mock(return_value=session)
    monkeypatch.setattr(net.aiohttp, "ClientSession", start)
    http = net.SafeHttp(user_agent="test", retries=1, backoff_s=0, host_check=Mock(), resolver=resolver)
    await http.start()
    await http.start()
    connector.assert_called_once_with(resolver=resolver, limit=10)
    assert start.call_count == 1 and start.call_args.kwargs["trust_env"] is False
    yield http, session.get
    await http.close()
    session.close.assert_awaited_once()


@pytest.mark.parametrize(
    "ips",
    [
        case("Сервер имён не вернул адресов → соединение запрещено", []),
        case("Сервер имён вернул локальный адрес → соединение запрещено", ["127.0.0.1"]),
        case("Вместе с публичным адресом получен частный → отклонён весь ответ", ["8.8.8.8", "10.1.2.3"]),
        case("Сервер имён вернул только публичный адрес → разрешено соединение", ["8.8.8.8"]),
    ],
)
async def test_dns_rejects_entire_mixed_answer(ips):
    inner = AsyncMock()
    inner.resolve.return_value = [{"host": ip} for ip in ips]
    resolver = net.GuardedResolver(inner)
    if ips == ["8.8.8.8"]:
        assert await resolver.resolve("test.example") == inner.resolve.return_value
    else:
        with pytest.raises(net.UnsafeAddressError):
            await resolver.resolve("test.example")
    await resolver.close()
    inner.close.assert_awaited_once()


@pytest.mark.parametrize(
    "limit,declared,err",
    [
        case("4 байта без указанного размера при лимите 5 → файл сохранён целиком", 5, None, None),
        case("Заявлено и получено ровно 4 байта при лимите 4 → файл сохранён", 4, 4, None),
        case("Заявлено 4 байта при лимите 3 → отказ по размеру источника ({err})", 3, 4, "E-SIZE-SOURCE"),
        case(
            "Размер неизвестен, получено 4 байта при лимите 3 → чтение прервано ({err})",
            3,
            None,
            "E-SIZE-SOURCE",
        ),
    ],
)
async def test_download_compares_header_and_stream(client, tmp_path, limit, declared, err):
    http, get = client
    first = response(302, location="/new.mp3")
    last = response(size=declared)
    get.side_effect = [first, last]
    target = tmp_path / "output"
    fetch = http.download(URL1, target, max_bytes=limit, timeout_s=1)
    if err:
        with pytest.raises(BotError) as exc:
            await fetch
        assert exc.value.code == err
    else:
        assert await fetch == 4
        assert target.read_bytes() == b"1234"
    assert get.await_args_list[-1] == call(URL("https://test.example/new.mp3"), allow_redirects=False)
    assert http._host_check.call_count == 2
    first.release.assert_called_once()
    last.release.assert_called_once()


@pytest.mark.parametrize(
    "replies,reason",
    [
        case(
            "Ответы 429 и 503 → после одной повторной попытки загрузка прекращена ({reason})",
            [response(429), response(503)],
            "E-DL-FAIL",
        ),
        case("Файл не найден, код 404 → запрос не повторяется ({reason})", [response(404)], "E-DL-FAIL"),
        case(
            "Ответ источника содержит некорректный JSON → данные отклонены ({reason})",
            [response(body=b"{oops")],
            "E-DL-FAIL",
        ),
        case(
            "Ответ JSON больше 4 байт → данные отклонены ({reason})", [response(body=b"[123]")], "E-DL-FAIL"
        ),
        case(
            "Повторяется одно перенаправление → запросы остановлены ({reason})",
            [response(302, location=URL1)] * 4,
            "E-DL-FAIL",
        ),
        case(
            "Источник заблокирован → отказ без повторов ({reason})",
            [BotError("E-URL-BLOCKED")],
            "E-URL-BLOCKED",
        ),
        case(
            "Обнаружен внутренний адрес → запрос отклонён без повтора ({reason})",
            [net.UnsafeAddressError("private")],
            "E-URL-INVALID",
        ),
        case(
            "Первая попытка превысила время ожидания → повтор успешно вернул данные",
            [asyncio.TimeoutError(), response(body=b"[2]")],
            None,
        ),
    ],
)
async def test_retry_policy_and_json(client, replies, reason):
    http, get = client
    get.side_effect = replies
    if reason:
        with pytest.raises(BotError) as exc:
            await http.get_json(URL1, max_bytes=4)
        assert exc.value.code == reason
    else:
        assert await http.get_json(URL1, max_bytes=4) == [2]
    assert get.await_count == len(replies)


@pytest.mark.parametrize("mime", ["application/zip", "text/html; charset=utf-8"])
async def test_download_rejects_non_audio_before_writing(client, tmp_path, mime):
    """Источник вернул «{mime}» вместо аудио → отказ до записи на диск (E-FMT)"""
    http, get = client
    get.return_value = response(mime=mime)
    with pytest.raises(BotError) as exc:
        await http.download(URL1, tmp_path / "file", max_bytes=500, timeout_s=1)
    assert exc.value.code == "E-FMT" and not (tmp_path / "file").exists()


async def test_telegram_retry_budget(monkeypatch):
    """Telegram каждый раз просит подождать 6 с → после 5 пауз и 6 попыток повторы прекращены"""
    delay = AsyncMock()
    monkeypatch.setattr(tg.asyncio, "sleep", delay)
    retry = TelegramRetryAfter(method=GetMe(), message="slow", retry_after=6)
    request = AsyncMock(side_effect=retry)
    with pytest.raises(TelegramRetryAfter):
        await tg.tg_call(request)
    assert request.await_count == 6 and delay.await_args_list == [call(6)] * 5


@pytest.mark.parametrize(
    "exc",
    [
        case("Несколько быстрых статусов → отправлено одно итоговое изменение без кнопок", None),
        case(
            "Telegram отклонил обновление статуса → повторной правки и сбоя задания нет",
            TelegramBadRequest(method=GetMe(), message="invalid"),
        ),
        case("Системная ошибка при обновлении статуса → повторной правки и сбоя задания нет", OSError()),
    ],
)
async def test_single_status_edit_coalesces_updates(monkeypatch, exc):
    delay = AsyncMock()
    monkeypatch.setattr(tg.asyncio, "sleep", delay)
    bot = AsyncMock()
    bot.edit_message_text.side_effect = exc
    status = tg.StatusMessage(bot, 7, 13, "accepted")
    status.set("fetching")
    status.set("uploading")
    await status.finish("sent")
    status.set("late")
    assert 2.5 < delay.await_args.args[0] <= 3
    bot.edit_message_text.assert_awaited_once_with(chat_id=7, message_id=13, text="sent", reply_markup=None)

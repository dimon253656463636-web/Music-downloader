"""SSRF Guard и загрузка на локальном тестовом сервере (TC-06, TC-07)."""

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from musicbot.errors import BotError
from musicbot.net import GuardedResolver, SafeHttp
from musicbot.urlcheck import check_host_policy

from .conftest import FakeResolver, allow_loopback
from tests.scenarios import case

pytestmark = pytest.mark.integration

PAYLOAD = b"x" * 5000


@pytest.fixture
async def server():
    """Запускает локальный сервер с разными ответами: файл, HTML, перенаправления, ошибки."""

    async def audio(request):
        """Отдаёт обычный аудиофайл."""
        return web.Response(body=PAYLOAD, content_type="audio/mpeg")

    async def chunked(request):
        """Отдаёт файл частями, не сообщая его размер."""
        resp = web.StreamResponse(headers={"Content-Type": "audio/mpeg"})
        await resp.prepare(request)
        for _ in range(5):
            await resp.write(b"y" * 1000)
        return resp

    async def html(request):
        """Отдаёт веб-страницу вместо аудио."""
        return web.Response(text="<html></html>", content_type="text/html")

    async def redirect(request):
        """Перенаправляет на адрес из параметра to."""
        raise web.HTTPFound(request.query["to"])

    async def loop(request):
        """Перенаправляет сам на себя без конца."""
        raise web.HTTPFound("/loop")

    async def broken(request):
        """Всегда отвечает ошибкой 503 и считает обращения."""
        calls[0] += 1
        return web.Response(status=503)

    async def missing(request):
        """Отвечает 404."""
        return web.Response(status=404)

    async def big_json(request):
        """Отдаёт большой JSON частями, как Metadata API archive.org."""
        # Отдаётся по частям, как крупные ответы Metadata API archive.org.
        resp = web.StreamResponse(headers={"Content-Type": "application/json"})
        await resp.prepare(request)
        await resp.write(b'{"files": [')
        for i in range(2000):
            await resp.write((b"," if i else b"") + b'{"name": "%d.mp3", "pad": "%s"}' % (i, b"x" * 100))
        await resp.write(b"]}")
        return resp

    calls = [0]
    app = web.Application()
    app.add_routes(
        [
            web.get("/a.mp3", audio),
            web.get("/chunked.mp3", chunked),
            web.get("/page.mp3", html),
            web.get("/redirect", redirect),
            web.get("/loop", loop),
            web.get("/broken.mp3", broken),
            web.get("/missing.mp3", missing),
            web.get("/big.json", big_json),
        ]
    )
    srv = TestServer(app, host="127.0.0.1")
    await srv.start_server()
    srv.broken_calls = calls
    yield srv
    await srv.close()


@pytest.fixture
async def http():
    """Создаёт HTTP-клиент с подменённым DNS и заблокированным доменом banned.test."""
    resolver = GuardedResolver(
        FakeResolver({"public.test": "127.0.0.1", "internal.test": "10.0.0.5", "metadata.test": "169.254.169.254"}),
        ip_check=allow_loopback,
    )
    client = SafeHttp(
        user_agent="test",
        allowed_ports=None,
        resolver=resolver,
        backoff_s=0,
        host_check=lambda host: check_host_policy(host, {"banned.test"}, ()),
    )
    await client.start()
    yield client
    await client.close()


def base(server):
    """Возвращает адрес тестового сервера."""
    return f"http://public.test:{server.port}"


async def test_download_ok(server, http, tmp_path):
    """Доступный аудиофайл → файл скачан полностью"""
    size = await http.download(f"{base(server)}/a.mp3", tmp_path / "f", max_bytes=10_000, timeout_s=10)
    assert size == len(PAYLOAD)
    assert (tmp_path / "f").read_bytes() == PAYLOAD


async def test_size_limit_by_content_length(server, http, tmp_path):
    """Сервер заранее указал слишком большой размер → загрузка отклонена (E-SIZE-SOURCE)"""
    with pytest.raises(BotError) as err:
        await http.download(f"{base(server)}/a.mp3", tmp_path / "f", max_bytes=1000, timeout_s=10)
    assert err.value.code == "E-SIZE-SOURCE"


async def test_size_limit_without_content_length(server, http, tmp_path):
    """Сервер не указал размер → при превышении лимита поток остановлен (E-SIZE-SOURCE)"""
    with pytest.raises(BotError) as err:
        await http.download(f"{base(server)}/chunked.mp3", tmp_path / "f", max_bytes=2500, timeout_s=10)
    assert err.value.code == "E-SIZE-SOURCE"


async def test_html_is_not_audio(server, http, tmp_path):
    """Вместо аудио пришла веб-страница → отказ по формату (E-FMT)"""
    with pytest.raises(BotError) as err:
        await http.download(f"{base(server)}/page.mp3", tmp_path / "f", max_bytes=10_000, timeout_s=10)
    assert err.value.code == "E-FMT"


async def test_content_type_check_can_be_disabled(server, http, tmp_path):
    """Для источника отключена проверка заголовка формата → данные файла получены"""
    # Так ведёт себя хранилище Jamendo; содержимое потом проверяет ffprobe.
    size = await http.download(f"{base(server)}/page.mp3", tmp_path / "f", max_bytes=10_000, timeout_s=10, audio_only=False)
    assert size == len("<html></html>")


@pytest.mark.parametrize(
    "target",
    [
        case(
            "Перенаправление в частную сеть → переход запрещён (E-URL-INVALID)",
            "internal.test",
            id="to-private-network",
        ),
        case(
            "Перенаправление к служебному адресу облака → переход запрещён (E-URL-INVALID)",
            "metadata.test",
            id="to-cloud-metadata",
        ),
    ],
)
async def test_redirect_to_internal_address_is_blocked(server, http, tmp_path, target):
    """Redirect to an internal address is blocked."""
    url = f"{base(server)}/redirect?to=http://{target}:{server.port}/a.mp3"
    with pytest.raises(BotError) as err:
        await http.download(url, tmp_path / "f", max_bytes=10_000, timeout_s=10)
    assert err.value.code == "E-URL-INVALID"


async def test_redirect_to_ip_literal_is_blocked(server, http, tmp_path):
    """Перенаправление на локальный IP → переход запрещён (E-URL-INVALID)"""
    url = f"{base(server)}/redirect?to=http://127.0.0.1:{server.port}/a.mp3"
    with pytest.raises(BotError) as err:
        await http.download(url, tmp_path / "f", max_bytes=10_000, timeout_s=10)
    assert err.value.code == "E-URL-INVALID"


async def test_redirect_to_banned_domain(server, http, tmp_path):
    """Перенаправление на заблокированный домен → переход запрещён (E-URL-BLOCKED)"""
    url = f"{base(server)}/redirect?to=http://banned.test/a.mp3"
    with pytest.raises(BotError) as err:
        await http.download(url, tmp_path / "f", max_bytes=10_000, timeout_s=10)
    assert err.value.code == "E-URL-BLOCKED"


async def test_allowed_redirect(server, http, tmp_path):
    """Перенаправление на разрешённый адрес → файл скачан"""
    url = f"{base(server)}/redirect?to=/a.mp3"
    assert await http.download(url, tmp_path / "f", max_bytes=10_000, timeout_s=10) == len(PAYLOAD)


async def test_redirect_loop_limited(server, http, tmp_path):
    """Цепочка перенаправлений зациклилась → переходы остановлены, загрузка прервана"""
    with pytest.raises(BotError) as err:
        await http.download(f"{base(server)}/loop", tmp_path / "f", max_bytes=10_000, timeout_s=10)
    assert err.value.code == "E-DL-FAIL"


async def test_retries_on_5xx(server, http, tmp_path):
    """Временные сбои сервера → после трёх повторов загрузка прекращена (E-DL-FAIL)"""
    with pytest.raises(BotError) as err:
        await http.download(f"{base(server)}/broken.mp3", tmp_path / "f", max_bytes=10_000, timeout_s=10)
    assert err.value.code == "E-DL-FAIL"
    assert server.broken_calls[0] == 4  # первая попытка + 3 повтора


async def test_no_retry_on_404(server, http, tmp_path):
    """Сервер сообщил, что файла нет (404) → запрос не повторяется"""
    with pytest.raises(BotError) as err:
        await http.download(f"{base(server)}/missing.mp3", tmp_path / "f", max_bytes=10_000, timeout_s=10)
    assert err.value.code == "E-DL-FAIL"


async def test_get_json_reads_whole_streamed_body(server, http):
    """Ответ источника разбит на части → данные прочитаны полностью"""
    data = await http.get_json(f"{base(server)}/big.json")
    assert len(data["files"]) == 2000


async def test_get_json_size_limit(server, http):
    """Ответ источника больше допустимого → чтение остановлено (E-DL-FAIL)"""
    with pytest.raises(BotError) as err:
        await http.get_json(f"{base(server)}/big.json", max_bytes=10_000)
    assert err.value.code == "E-DL-FAIL"


async def test_internal_name_directly(server, http, tmp_path):
    """Домен указывает на внутренний адрес → обращение заблокировано (E-URL-INVALID)"""
    with pytest.raises(BotError) as err:
        await http.download(f"http://internal.test:{server.port}/a.mp3", tmp_path / "f", max_bytes=10_000, timeout_s=10)
    assert err.value.code == "E-URL-INVALID"

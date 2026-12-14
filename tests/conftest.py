"""Общие помощники тестов и понятный отчёт о результатах."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
from pathlib import Path

import pytest
from aiohttp.abc import AbstractResolver

from musicbot.urlcheck import is_public_ip

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not found")


# --- Понятный отчёт о тестах -------------------------------------------------------------------
# Каждая строка журнала получает пояснение из первой строки docstring теста
# («PASSED - Streaming service link is refused as protected»), а в конце печатается итог по разделам
# и список упавших проверок с файлом и строкой.

#: Разделы итога — в порядке пути трека через бота.
AREAS = {
    "test_ui.py": "Bot interface (buttons, start of dialog)",
    "test_urlcheck.py": "Link checks (formats, blocked services, IP addresses)",
    "test_net.py": "Safe downloading (size limits, redirects, retries)",
    "test_archive_org.py": "Internet Archive source",
    "test_wikimedia.py": "Wikimedia Commons source",
    "test_jamendo.py": "Jamendo source",
    "test_media.py": "Audio conversion to MP3 (FFmpeg)",
    "test_jobs.py": "Full track pipeline (link -> MP3 in chat)",
    "test_storage_limits.py": "Database and rate limits",
    "test_config_i18n.py": "Settings and bot texts",
    "test_instance.py": "Startup, restarts, single copy",
}


def _area(nodeid: str) -> str:
    """Возвращает раздел отчёта, к которому относится тест."""
    file = nodeid.split("::", 1)[0].rsplit("/", 1)[-1]
    return f"{AREAS.get(file, file)} [{file}]"


def _description(item: pytest.Item) -> str:
    """Возвращает описание теста: первую строку docstring, а без неё — имя теста словами."""
    doc = getattr(getattr(item, "function", None), "__doc__", None) or ""
    first = doc.strip().splitlines()[0].strip() if doc.strip() else ""
    if not first:  # без docstring — читаемое имя теста
        first = getattr(item, "originalname", item.name).removeprefix("test_").replace("_", " ").capitalize()
    return first.rstrip(".")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Добавляет к результату теста его описание."""
    outcome = yield
    outcome.get_result().description = _description(item)


def pytest_report_teststatus(report, config):
    """Дописывает описание теста к PASSED, FAILED и SKIPPED в журнале."""
    description = getattr(report, "description", "")
    if report.when == "call" and report.passed:
        return "passed", ".", (f"PASSED - {description}", {"green": True})
    if report.when == "call" and report.failed:
        return "failed", "F", (f"FAILED - {description}", {"red": True, "bold": True})
    if report.skipped and report.when in ("setup", "call"):
        reason = report.longrepr[2] if isinstance(report.longrepr, tuple) else ""
        reason = reason.removeprefix("Skipped: ")
        return "skipped", "s", (f"SKIPPED - {description} (reason: {reason})", {"yellow": True})
    return None


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Печатает в конце итог по разделам и список упавших проверок."""
    tr = terminalreporter
    counts: dict[str, dict[str, int]] = {}
    problems = []
    for category in ("passed", "failed", "error", "skipped"):
        for report in tr.stats.get(category, []):
            nodeid = getattr(report, "nodeid", "")
            if not nodeid:
                continue
            area = _area(nodeid)
            counts.setdefault(area, {"passed": 0, "failed": 0, "error": 0, "skipped": 0})[category] += 1
            if category in ("failed", "error"):
                problems.append((area, report))
    if not counts:
        return

    order = [_area(file) for file in AREAS]
    areas = sorted(counts, key=lambda a: (order.index(a) if a in order else len(order), a))
    width = max(len(a) for a in areas)
    tr.write_sep("=", "What was checked")
    for area in areas:
        c = counts[area]
        total = sum(c.values())
        broken = c["failed"] + c["error"]
        if broken:
            tag, note, markup = "[FAIL]", f"  <- {broken} failed", {"red": True, "bold": True}
        elif c["skipped"]:
            tag, note, markup = "[SKIP]", f"  ({c['skipped']} skipped)", {"yellow": True}
        else:
            tag, note, markup = "[OK]", "", {"green": True}
        tr.write_line(f"  {tag:<6} {area:<{width}}  {c['passed']:>3}/{total:<3} passed{note}", **markup)

    total = sum(sum(c.values()) for c in counts.values())
    passed = sum(c["passed"] for c in counts.values())
    skipped = sum(c["skipped"] for c in counts.values())
    tr.write_line("")
    if problems:
        tr.write_line(f"  RESULT: {len(problems)} of {total} checks FAILED - details below", red=True, bold=True)
        tr.write_line("")
        tr.write_line("Failed checks:", red=True, bold=True)
        tr.write_line("  (in 'why': 'assert A == B' means the bot produced A, but B was expected)")
        for area, report in problems:
            stage = "" if report.when == "call" else f" (crashed during {report.when})"
            tr.write_line(f"  x {getattr(report, 'description', report.nodeid)}{stage}", red=True)
            tr.write_line(f"      area:  {area}")
            tr.write_line(f"      test:  {report.nodeid}")
            crash = getattr(report.longrepr, "reprcrash", None)
            if crash is not None:
                path = crash.path
                try:
                    path = os.path.relpath(path, config.rootpath)
                except ValueError:
                    pass
                tr.write_line(f"      where: {path}:{crash.lineno}")
                tr.write_line(f"      why:   {crash.message.splitlines()[0][:300]}")
    elif skipped:
        tr.write_line(f"  RESULT: {passed} of {total} checks passed, {skipped} skipped (see [SKIP] above)", yellow=True, bold=True)
    else:
        tr.write_line(f"  RESULT: all {total} checks passed - the bot works as specified", green=True, bold=True)


class FakeResolver(AbstractResolver):
    """Подменяет DNS: возвращает заранее заданный IP для каждого имени."""

    def __init__(self, mapping: dict[str, str]) -> None:
        """Запоминает таблицу «имя → IP»."""
        self.mapping = mapping

    async def resolve(self, host, port=0, family=socket.AF_INET):
        """Возвращает IP из таблицы. Вызывает OSError, если имени в ней нет."""
        if host not in self.mapping:
            raise OSError(f"unknown host {host}")
        return [
            {"hostname": host, "host": self.mapping[host], "port": port, "family": socket.AF_INET, "proto": 0, "flags": socket.AI_NUMERICHOST}
        ]

    async def close(self) -> None:
        """Ничего не делает: закрывать нечего."""


def allow_loopback(ip: str) -> bool:
    """Разрешает 127.0.0.1: в тестах локальный сервер играет роль внешнего источника."""
    return ip == "127.0.0.1" or is_public_ip(ip)


def make_audio(path: Path, seconds: float = 2.0, codec_args: tuple[str, ...] = ()) -> Path:
    """Создаёт через FFmpeg тестовый звук заданной длины."""
    subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", *codec_args, str(path)],
        check=True,
    )
    return path


def make_image(path: Path, size: str = "800x600") -> Path:
    """Создаёт через FFmpeg одноцветную картинку."""
    subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c=red:s={size}", "-frames:v", "1", str(path)],
        check=True,
    )
    return path

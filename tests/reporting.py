"""Выводит одну строку на проверку после подготовки, выполнения и очистки."""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

import pytest

from scripts.readable_results import LABELS, write_report
from tests.scenarios import describe

AREAS = {
    "test_acceptance": "Приёмка и граничные значения",
    "test_alerts_icons": "Уведомления и кнопки меню",
    "test_archive_org": "Internet Archive",
    "test_config_i18n": "Настройки и переводы",
    "test_instance": "Запуск и перезапуск",
    "test_jamendo": "Jamendo",
    "test_jobs": "Загрузка, обработка и отправка аудио",
    "test_media": "Проверка аудио и конвертация в MP3",
    "test_net": "Скачивание, ограничения и перенаправления",
    "test_storage_limits": "База данных и лимиты запросов",
    "test_ui": "Меню и действия в чате",
    "test_unit_boundaries": "Ошибки источников, адресов и запуска",
    "test_unit_handlers": "Команды, история и права доступа",
    "test_unit_lifecycle": "Запуск, очистка и восстановление",
    "test_unit_media": "Обработка медиафайлов и настройки",
    "test_unit_queue": "Очередь и блокировки",
    "test_unit_storage": "Хранение записей и сроки действия",
    "test_unit_transport": "Сеть, повторы запросов и статусы",
    "test_urlcheck": "Проверка ссылок и адресов",
    "test_wikimedia": "Wikimedia Commons",
}
PHASES = {"setup": "Подготовка", "call": "Проверка", "teardown": "Завершение"}
COLORS = {"passed": "green", "skipped": "yellow", "xfailed": "yellow", "xpassed": "yellow"}


def problem(report, root):
    """Сохраняет подлинную причину. Порядок операндов assert не задаёт их смысл."""
    if report.skipped:
        reason = getattr(report, "wasxfail", None)
        if reason is None and isinstance(report.longrepr, tuple):
            reason = str(report.longrepr[2]).removeprefix("Skipped: ")
        return str(reason or report.longrepr or "Причина пропуска не указана")
    crash = getattr(report.longrepr, "reprcrash", None)
    if not crash:
        return str(report.longrepr or "Ожидалось падение, но проверка прошла")
    try:
        path = os.path.relpath(crash.path, root)
    except ValueError:
        path = crash.path
    message = crash.message.strip()
    if message.startswith("assert "):
        message = "Не выполнено условие " + message[7:]
    elif message.startswith("Failed: DID NOT RAISE"):
        message = message.replace("Failed: DID NOT RAISE", "Не возникла ожидаемая ошибка", 1)
    return f"{PHASES[report.when]} · {path}:{crash.lineno}\n{message}"


class Results:
    def __init__(self, config):
        self.config = config
        self.rows = {}
        self.last_area = None
        self.output = None
        # В перенаправленном потоке Windows без UTF-8 pytest заменяет кириллицу кодами символов.
        if sys.platform == "win32" and getattr(sys.__stdout__, "reconfigure", None):
            try:
                "Проверка → результат".encode(sys.__stdout__.encoding)
            except UnicodeEncodeError:
                sys.__stdout__.reconfigure(encoding="utf-8")

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_makereport(self, item, call):
        report = yield
        if item.nodeid not in self.rows:
            scenario, _, expected = describe(item).partition(" → ")
            self.rows[item.nodeid] = {
                "id": item.nodeid,
                "area": AREAS.get(item.path.stem, item.path.stem),
                "kind": "Модульный" if item.get_closest_marker("unit") else "Интеграционный",
                "scenario": scenario,
                "expected": expected,
                "status": "pending",
                "detail": "",
            }
        row = self.rows[item.nodeid]
        if report.failed:
            status = "failed" if report.when == "call" else "error"
        elif hasattr(report, "wasxfail"):
            status = "xfailed" if report.skipped else "xpassed"
        elif report.skipped:
            status = "skipped"
        elif report.when == "call":
            status = "passed"
        else:
            return report
        if row["status"] not in ("failed", "error"):
            row["status"] = status
        if status != "passed":
            row["detail"] = (row["detail"] + "\n" + problem(report, self.config.rootpath)).strip()
        return report

    @pytest.hookimpl(wrapper=True)
    def pytest_report_teststatus(self, report, config):
        # Сохраняем категории pytest для статистики, плагинов и обработки ошибок.
        category, letter, word = yield
        if report.nodeid in self.rows and config.get_verbosity("test_cases") <= 0:
            letter = ""
        return category, letter, word

    def pytest_runtest_logfinish(self, nodeid, location):
        tr = self.config.pluginmanager.get_plugin("terminalreporter")
        if tr is None or nodeid not in self.rows:
            return
        row = self.rows[nodeid]
        if self.last_area != row["area"]:
            self.last_area = row["area"]
            tr.write_sep("-", self.last_area)
        status = row["status"]
        color = COLORS.get(status, "red")
        message = f"[{LABELS[status]}] {row['scenario']}"
        if row["expected"]:
            arrow = " → " if status == "passed" else " · Ожидалось — "
            message += arrow + row["expected"]
        tr.write_line(message, **{color: True})
        if row["detail"]:
            tr.write_line("    " + row["detail"].replace("\n", "\n    "))
        if self.config.option.verbose > 0 or status != "passed":
            tr.write_line(f"    {nodeid}", cyan=True)

    @pytest.hookimpl(tryfirst=True)
    def pytest_sessionfinish(self, session, exitstatus):
        if not self.rows:
            return
        results = list(self.rows.values())
        destination = os.environ.get("MUSICBOT_RESULTS_JSON")
        if destination:
            Path(destination).write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
        else:
            self.output = self.config.rootpath / "output" / "tests" / "Results.html"
            write_report(self.output, results, complete=exitstatus == 0 and len(results) == session.testscollected)

    def pytest_terminal_summary(self, terminalreporter, exitstatus):
        tr = terminalreporter
        if not self.rows:
            if exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED:
                tr.write_line("Не выбрано ни одной проверки. Проверьте путь и фильтр -k.", yellow=True)
            return
        counts = Counter(row["status"] for row in self.rows.values())
        tr.write_sep("=", "Итог проверок")
        groups = {}
        for row in self.rows.values():
            groups.setdefault(row["area"], Counter())[row["status"]] += 1
        if len(groups) > 1:
            for area, stats in groups.items():
                tr.write_line(f"  {area:<44} {stats['passed']:>3} из {stats.total():<3}")
        tr.write_line("  ·  ".join(f"{LABELS[key]} — {counts[key]}" for key in LABELS if counts[key]))
        if exitstatus or counts["passed"] != len(self.rows):
            for row in self.rows.values():
                if row["status"] in ("failed", "error", "pending"):
                    tr.write_line(f"  {row['area']} — {row['scenario']}", red=True)
                    tr.write_line(f"  Ожидалось — {row['expected']}")
                    tr.write_line("  " + row["detail"].replace("\n", "\n  "))
                    tr.write_line(f"  {row['id']}")
            if exitstatus and counts["passed"] == len(self.rows):
                tr.write_line("Прогон завершился с ошибкой. Проверьте сообщения pytest выше.", red=True)
        else:
            tr.write_line(f"Все выбранные проверки пройдены ({len(self.rows)} из {len(self.rows)}).", green=True)
        if self.output:
            tr.write_line(f"Подробный отчёт — {self.output}")

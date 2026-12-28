"""Два независимых прогона и проверка покрытия по SR-NF-13. Внешняя сеть не нужна."""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

if __package__:
    from .readable_results import write_report
else:
    from readable_results import write_report

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "defense"
DATA = ROOT / "data"
MINIMUM = 90


def run(*args: str, cases_path: Path | None = None) -> int:
    env = os.environ.copy()
    env.update(PYTHONUTF8="1", COVERAGE_FILE=str(DATA / ".coverage-defense"))
    # Выбор группы, пути отчётов и метрика задаются только здесь.
    env.pop("PYTEST_ADDOPTS", None)
    if cases_path:
        env["MUSICBOT_RESULTS_JSON"] = str(cases_path)
    return subprocess.run([sys.executable, "-m", *args], cwd=ROOT, env=env, check=False).returncode


def suite(group: str) -> tuple[bool, str, list[dict]]:
    xml = OUT / f"{group}.xml"
    cases_path = DATA / f"results-{group}.json"
    cases_path.unlink(missing_ok=True)
    xml.unlink(missing_ok=True)
    args = ["pytest", "-q", "-rs", "--tb=short", "-m", group, f"--junitxml={xml}"]
    if group == "unit":
        args = ["coverage", "run", "--branch", "--source=musicbot", "-m", *args]
    code = run(*args, cases_path=cases_path)
    if not xml.exists():
        raise RuntimeError(f"Нет отчёта {xml.name}, код возврата {code}")
    tree = ET.parse(xml)
    suites = tree.findall("testsuite")
    tests, failed, errors, skipped = (
        sum(int(s.get(key, "0")) for s in suites) for key in ("tests", "failures", "errors", "skipped")
    )
    # Для публикации отчёта локальное имя компьютера не требуется.
    for node in suites:
        node.attrib.pop("hostname", None)
    tree.write(xml, encoding="utf-8", xml_declaration=True)
    passed = tests - failed - errors - skipped
    ok = code == 0 and passed == tests and tests > 0
    row = f"| [{group}]({xml.name}) | {tests} | {passed} | {failed} | {errors} | {skipped} |"
    cases = json.loads(cases_path.read_text(encoding="utf-8")) if cases_path.exists() else []
    if len(cases) != tests or any(entry["status"] != "passed" for entry in cases):
        ok = False
    return ok, row, cases


def fraction(n: int, total: int) -> str:
    return f"{n}/{total} · {100 * n / total:.2f}%" if total else "—"


def breakdown(report: dict) -> tuple[bool, str]:
    files = {Path(k).as_posix(): v["summary"] for k, v in report["files"].items()}
    expected = {p.relative_to(ROOT).as_posix() for p in (ROOT / "musicbot").rglob("*.py")}
    if not expected or expected != files.keys():
        raise RuntimeError(f"Неполный список модулей: {expected.symmetric_difference(files)}")
    rows = []
    passed = 0
    nonempty = 0
    for path, s in sorted(files.items()):
        lines = s["num_statements"]
        covered = s["covered_lines"]
        meets = 100 * covered >= MINIMUM * lines
        if lines:
            nonempty += 1
            passed += int(meets)
        mark = ("Да" if meets else "**Нет**") if lines else "Нет строк"
        branches = fraction(s["covered_branches"], s["num_branches"])
        rows.append(f"| `{path}` | {fraction(covered, lines)} | {branches} | {mark} |")

    s = report["totals"]
    all_lines = fraction(s["covered_lines"], s["num_statements"])
    all_branches = fraction(s["covered_branches"], s["num_branches"])
    result = f"""Выполнено **{all_lines}** исполняемых строк. Порог {MINIMUM}% достигнут в **{passed} из {nonempty}** модулей с исполняемыми строками. Ветви **{all_branches}**.

Для каждого файла проверяется неокруглённое отношение числа выполненных строк к числу исполняемых строк. В отчёт входят все файлы `musicbot/**/*.py`. Пустые модули показаны отдельно. Процент в [HTML coverage.py](html/index.html) объединяет строки и ветви. Для SR-NF-13 учитываются только строки из прогона `unit`.

| Файл | Строки | Ветви | ≥ {MINIMUM}% строк |
| --- | ---: | ---: | --- |"""
    return passed == nonempty and nonempty > 0, "\n".join([result, *rows])


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(exist_ok=True)
    target = OUT / "README.md"
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    target.write_text(f"# Проверка начата {started}\n\nИтог ещё не сформирован.\n", encoding="utf-8")
    unit_ok, unit, unit_cases = suite("unit")
    json_file = OUT / "coverage.json"
    if run("coverage", "json", "-o", str(json_file)) or run("coverage", "html", "-d", str(OUT / "html")):
        raise RuntimeError("Не удалось сформировать отчёт покрытия")
    coverage_ok, table = breakdown(json.loads(json_file.read_text(encoding="utf-8")))
    integration_ok, integration, integration_cases = suite("integration")
    ok = unit_ok and integration_ok and coverage_ok
    report = OUT / "Results.html"
    write_report(report, unit_cases + integration_cases, complete=unit_ok and integration_ok)
    status = "Локальные проверки пройдены" if ok else "Локальные проверки не пройдены"
    text = f"""# MusicBot · Итог локального тестирования

**{status}.** [Протокол Telegram](Telegram.md) заполняется отдельно по результатам работы в клиенте.

[Результаты всех проверок на русском](Results.html) можно отфильтровать по разделу, типу теста и результату. В каждой строке указаны условия и ожидаемая реакция. При отказе по лимиту проверка пройдена, если бот правильно отклонил запрос.

Начало прогона {started}. {platform.system()} {platform.release()}, Python {platform.python_version()}, pytest {version("pytest")}, coverage.py {version("coverage")}.

| Набор и журнал JUnit | Всего | Пройдено | Провалы | Ошибки | Пропуски |
| --- | ---: | ---: | ---: | ---: | ---: |
{unit}
{integration}

## Как показать тесты

1. Откройте [сценарии приёмки](../../StRS.md) и [системные требования](../../SRS.md), разделы 10–12. Сопоставьте номер сценария с проверкой из [карты тестов](Tests.md).
2. В [HTML-отчёте](html/index.html) выберите модуль. Видны выполненные и пропущенные строки, а также непроверенные исходы условий. Точные счётчики по файлам доступны в [JSON](coverage.json).
3. Для повторного прогона из корня проекта выполните `.\\.venv\\Scripts\\python.exe scripts\\verify_release.py`. Установка описана в [README](../../README.md). Процесс завершится с ошибкой при пропуске, падении, пустой группе или недоборе покрытия хотя бы в одном непустом модуле.

## Модульное покрытие

{table}
"""
    target.write_text(text, encoding="utf-8")
    print(status, target)
    print("Пояснения к каждой проверке —", report)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

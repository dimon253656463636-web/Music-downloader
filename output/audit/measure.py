"""Повторяемое измерение покрытия проекта с отдельной оценкой модульного набора."""
from pathlib import Path
import argparse
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent.parent
TOOLS = ROOT / "data" / "audit-tools"
GOAL = 90


def run(selected):
    suffix = "-modules" if selected else ""
    label = "modules" if selected else "all"
    targets = (OUT / "modules.txt").read_text(encoding="utf-8-sig").splitlines() if selected else ["tests"]
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    if TOOLS.is_dir():
        env["PYTHONPATH"] = os.pathsep.join([str(TOOLS), env.get("PYTHONPATH", "")])
    env["COVERAGE_FILE"] = str(OUT / (".coverage-" + label))

    def coverage(*args):
        subprocess.run([sys.executable, "-m", "coverage", *args], cwd=ROOT, env=env, check=True)

    coverage("run", "--branch", "--source=musicbot", "-m", "pytest", "-q", "--tb=short",
             "--junitxml=" + str(OUT / f"pytest{suffix}.xml"), *targets)
    coverage("json", "-o", str(OUT / f"coverage-{label}.json"))
    coverage("html", "-d", str(OUT / f"html{suffix}"), "--title", f"MusicBot | {label} | lines + branches")


def missing(s):
    return max(0, (s["num_statements"] * GOAL + 99) // 100 - s["covered_lines"])


def percent(hit, total):
    if not total:
        return "—"
    return f"{100 * hit / total:.2f}%".replace(".", ",")


def lines(s):
    return percent(s["covered_lines"], s["num_statements"])


def branches(s):
    return percent(s["covered_branches"], s["num_branches"])


def report():
    def read(label):
        return json.loads((OUT / f"coverage-{label}.json").read_text(encoding="utf-8"))

    full, subset = read("all"), read("modules")
    if full["files"].keys() != subset["files"].keys():
        raise ValueError("Состав файлов двух измерений различается")
    data = []
    for name, row in full["files"].items():
        a, m = row["summary"], subset["files"][name]["summary"]
        if (a["num_statements"], a["num_branches"]) != (m["num_statements"], m["num_branches"]):
            raise ValueError(f"Различаются знаменатели покрытия в {name}")
        if a["num_statements"]:
            data.append((name.replace("\\", "/").removeprefix("musicbot/"), m, a))
    data.sort(key=lambda x: (x[2]["percent_statements_covered"], x[1]["percent_statements_covered"], x[0]))
    out = [
        "# Покрытие кода MusicBot",
        "",
        "В расчёте все файлы Python из `musicbot/`. Два пустых `__init__.py` без исполняемых строк в таблицу не входят. "
        "Порог применяется к строкам до округления. Знак «—» в столбце ветвей означает, что условий с ветвлением нет.",
        "",
        "| Прогон | Случаев | Строки | Ветви | Модули ≥ 90% | До 90% суммарно | До 90% в каждом |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"
    ]
    for j, suite, title, suffix in [(1, subset, "Модульная выборка", "-modules"), (2, full, "Все штатные", "")]:
        stats = suite["totals"]
        tests = ET.parse(OUT / f"pytest{suffix}.xml").find("testsuite").attrib
        if any(int(tests[k]) for k in ("errors", "failures", "skipped")):
            raise ValueError(f"Проверить протокол pytest{suffix}.xml")
        deficit = [missing(item[j]) for item in data]
        out.append(f"| {title} | {tests['tests']} | {stats['covered_lines']} / {stats['num_statements']} · {lines(stats)} "
                   f"| {stats['covered_branches']} / {stats['num_branches']} · {branches(stats)} "
                   f"| {deficit.count(0)} / {len(data)} | {missing(stats)} стр. | {sum(deficit)} стр. |")
    out += [
        "", "Расчёт дефицита при неизменном коде — округлить вверх 0,9 × число исполняемых строк, "
        "вычесть уже покрытые строки и ограничить результат снизу нулём. Для требования по каждому "
        "файлу дефициты суммируются. Это количество строк, не оценка количества тестов.",
        "",
        "| Модуль | Строк всего | Модульные | Все тесты | Ветви мод. | Ветви все | Не хватает строк, мод. / все |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"
    ]
    for name, m, a in data:
        out.append(f"| `{name}` | {a['num_statements']} | {lines(m)} | {lines(a)} | {branches(m)} | "
                   f"{branches(a)} | {missing(m)} / {missing(a)} |")
    out += [
        "", "### Как проверить строки",
        "", "[Подсветка модульной выборки](html-modules/index.html) · [Подсветка всего набора](html/index.html) · "
        "[Состав выборки](modules.txt) · [Данные по модулям](coverage-modules.json) · [Данные по всему набору](coverage-all.json)",
        "", f"coverage.py {full['meta']['version']} с `--branch` сводит строки и ветви в общий процент в HTML. "
        f"Для всего набора это {percent(full['totals']['covered_lines'] + full['totals']['covered_branches'], full['totals']['num_statements'] + full['totals']['num_branches'])}. "
        f"Из расчёта исключено строк по правилам coverage.py и существующим пометкам в коде — {full['totals']['excluded_lines']}. "
        "Новые исключения при аудите не вводились."
    ]
    (OUT / "coverage.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out[6:8]))
    return not any(missing(m) for _, m, _ in data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-only", action="store_true", help="Прочитать ранее полученные JSON и XML")
    parser.add_argument("--check", action="store_true", help="Код 1 при модульном покрытии хотя бы одного файла ниже 90%")
    args = parser.parse_args()
    if not args.report_only:
        run(False)
        run(True)
    passed = report()
    if args.check and not passed:
        print("Не достигнуто модульное покрытие 90% в каждом файле.")
        sys.exit(1)

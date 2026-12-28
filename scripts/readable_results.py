"""Автономный отчёт по фактическим результатам pytest. Для просмотра достаточно браузера."""

from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path

LABELS = {
    "passed": "Пройдено",
    "failed": "Не пройдено",
    "error": "Ошибка",
    "skipped": "Пропущено",
    "xfailed": "Ожидаемый сбой",
    "xpassed": "Неожиданный успех",
    "pending": "Не завершено",
}


def options(values):
    return "".join(f"<option>{escape(v)}</option>" for v in sorted(set(values)))


def render_case(row):
    status = row["status"]
    detail = f'<pre>{escape(row["detail"])}</pre>' if row["detail"] else ""
    state = "" if status == "passed" else " open"
    return f"""<article class="{status}">
<div class="label">{LABELS[status]}</div>
<div><small><span>{escape(row["kind"])}</span> · <span>{escape(row["area"])}</span></small>
<h3>{escape(row["scenario"])}</h3></div>
<div class="outcome">{escape(row["expected"])}</div>
<details{state}><summary>Тест и подробности</summary>
<code>{escape(row["id"])}</code>{detail}</details></article>"""


def write_report(path: Path, rows: list[dict], *, complete: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = Counter(r["status"] for r in rows)
    clean = complete and counts["passed"] == len(rows)
    title = "Все выбранные проверки пройдены" if clean else "Есть проверки, требующие внимания"
    when = datetime.now().astimezone().strftime("%d.%m.%Y · %H:%M:%S %z")
    metrics = "".join(
        f'<div><b>{counts[key]}</b>{label}</div>'
        for key, label in LABELS.items()
        if key in {"passed", "failed", "error", "skipped"} or counts[key]
    )
    status_options = "".join(
        f'<option value="{key}">{label}</option>' for key, label in LABELS.items() if counts[key]
    )
    page = f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MusicBot · Результаты тестирования</title><style>{CSS}</style></head>
<body><header><div class="wrap">
<small>MUSICBOT &nbsp; / &nbsp; ЛОКАЛЬНОЕ ТЕСТИРОВАНИЕ &nbsp; · &nbsp; {when}</small>
<h1>{title}</h1>
<div class="metrics"><div><b>{len(rows)}</b>Всего</div>{metrics}</div>
</div></header><main class="wrap">
<p>«Пройдено» означает, что поведение совпало с ожиданием. Если файл слишком большой,
правильный отказ тоже считается успехом. Для остальных строк откройте подробности и проверьте причину.</p>
<div class="filters">
<label>Поиск<input id="q" type="search" placeholder="Например, 2049 или E-RATE"></label>
<label>Результат<select id="status"><option value="">Все результаты</option>{status_options}</select></label>
<label>Тип<select id="kind"><option value="">Оба типа</option>{options(r["kind"] for r in rows)}</select></label>
<label>Раздел<select id="area"><option value="">Все разделы</option>{options(r["area"] for r in rows)}</select></label>
<button id="clear">Сбросить</button></div>
<div class="counter" role="status" id="counter">Показано {len(rows)} из {len(rows)}</div>
<div class="heading"><span>Результат</span><span>Что проверяли</span><span>Ожидаемое поведение</span></div>
{''.join(render_case(r) for r in rows)}
</main><script>{JS}</script></body></html>"""
    path.write_text(page, encoding="utf-8")


CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f3f6fa;color:#162f4c;font:16px/1.5 "Segoe UI",Arial,sans-serif}
.wrap{width:min(1190px,94%);margin:auto}header{background:#102c51;color:white;padding:30px 0;border-top:5px solid #54ceba}
h1{line-height:1.16;letter-spacing:-.025em;font-size:clamp(26px,3.4vw,40px);margin:14px 0 24px}
header small{letter-spacing:.07em;color:#b6d7f7}.metrics{display:flex;flex-wrap:wrap;gap:12px 36px}
.metrics div{border-left:2px solid #57ceba;padding-left:14px;font-size:14px}.metrics b{display:block;font-size:24px}
main{padding-bottom:56px}p{max-width:90ch;margin:24px 0}.filters{display:grid;grid-template-columns:2fr 1.2fr 1.2fr 1.8fr auto;gap:12px}
label,.counter{font-size:14px;color:#365272}input,select,button{font:inherit;height:42px;padding:0 10px;border:1px solid #bfcce0;border-radius:7px;color:#173451;background:white;width:100%;margin-top:4px}
label{min-width:0}button{align-self:end;width:auto;background:#194f95;color:white;cursor:pointer;font-size:14px}
.counter{margin:19px 0 8px}.heading,article{display:grid;grid-template-columns:144px 1fr 1.04fr;gap:5px 20px;align-items:start;padding:16px 20px}
.heading{background:#1b3b61;color:white;border-radius:10px 10px 0 0;font-weight:600}
article{background:white;border-bottom:1px solid #dae3ed;break-inside:avoid}article[hidden]{display:none}
article small{color:#58718e}h3{font-size:16px;margin:4px 0 0}.label{background:#ffebe9;color:#952e24;padding:5px 9px;border-radius:7px;width:fit-content;font-size:14px;font-weight:600}
.passed .label{background:#def5ed;color:#07644b}.skipped .label,.xfailed .label{background:#fff1d2;color:#835807}
.outcome{padding-top:25px}article>div,details,code{overflow-wrap:anywhere}details{grid-column:2/-1;color:#23528e;font-size:14px;min-width:0}
summary{cursor:pointer}pre,code{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.5 Consolas,monospace}
pre{background:#fff3f1;color:#80241d;padding:12px}code{display:block;margin-top:8px}
@media(max-width:840px){.filters{grid-template-columns:1fr 1fr}.heading{display:none}article{display:block;margin-bottom:12px;border-radius:10px}
.label{margin-bottom:6px}.outcome{padding:8px 0}.outcome:before{content:"Ожидалось — ";font-weight:600}}
@media print{.filters{display:none}header,.heading{background:white;color:#153154}details:not([open]){display:none}}
"""

JS = """
const get = id => document.getElementById(id);
const controls = ['q','status','kind','area'].map(get);
const rows = Array.from(document.querySelectorAll('article'), el => ({
  el, text:el.textContent.toLocaleLowerCase('ru'), status:el.className,
  kind:el.querySelector('small span').textContent, area:el.querySelector('small span:last-child').textContent
}));
function update() {
  const [query,status,kind,area] = controls.map(c=>c.value.trim());
  let count=0;
  for (const row of rows) {
    row.el.hidden = Boolean((status && status!==row.status) || (kind && kind!==row.kind) ||
       (area && area!==row.area) || !row.text.includes(query.toLocaleLowerCase('ru')));
    if (!row.el.hidden) count++;
  }
  get('counter').textContent = 'Показано '+count+' из '+rows.length;
}
for (const c of controls) c.addEventListener('input',update);
get('clear').onclick=()=>{for (const c of controls) c.value=''; update();};
update();
"""

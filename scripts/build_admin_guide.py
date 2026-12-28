"""Build the Russian MusicBot administrator manual. Windows, Python 3.11+, ReportLab.

Run python scripts/build_admin_guide.py [output_directory] from this project.
No bot startup, access to .env or connection to the running database is needed.
"""
from __future__ import annotations

import ast
import sys
from datetime import date
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from build_user_guides import (
    BLUE, BODY, BOT, DIM, FONT_DIR, Guide, H, INK, L, MINT, OUT, PALE, R,
    RULE, SPAN, TEAL, VERSION, W, WHITE, register_fonts, width,
)

DARK = "#132B4D"
AMBER = "#87410B"
WARM = "#FFF2DF"
TITLES = [
    "Содержание",
    "Установка в Windows",
    "Настройка доступа",
    "Первый запуск и проверка",
    "Автозапуск и остановка",
    "Доступ и источники",
    "Файлы и обработка",
    "Лимиты и хранение",
    "Команды владельца",
    "Как читать статистику",
    "Журналы и уведомления",
    "Диагностика по коду ошибки",
    "Резервная копия",
    "Восстановление и откат",
]
TAGS = [""] + ["Развёртывание"]*4 + ["Настройки"]*3 + ["Управление"]*2 + ["Диагностика"]*2 + ["Восстановление"]*2


def settings_defaults():
    """Get factory defaults from the source instead of the operator's local files."""
    tree = ast.parse((BOT / "config.py").read_text(encoding="utf-8"))
    settings = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Settings")
    blocked = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                   and getattr(node.targets[0], "id", "") == "DEFAULT_STREAMING_BLOCKLIST")
    values = {}
    for node in settings.body:
        if not isinstance(node, ast.AnnAssign):
            continue
        if node.target.id == "data_dir":
            value = ast.literal_eval(node.value.args[0])
        elif node.target.id == "streaming_blocklist":
            value = "см. ниже"
        else:
            value = ast.literal_eval(node.value)
        values[node.target.id] = "пусто" if value == "" else str(value)
    return values, blocked


class AdminGuide(Guide):
    def __init__(self, folder):
        self.lang = "ru"
        self.ru = True
        self.n = 0
        self.titles = TITLES
        self.defaults, self.blocked = settings_defaults()
        self.documented = set()
        self.output = folder / "MusicBot_Admin_Guide_RU.pdf"
        self.c = Canvas(str(self.output), pagesize=(W, H), pageCompression=1, lang="ru")
        self.c.setAuthor("MusicBot")
        self.c.setCreator("MusicBot")
        self.c.setTitle("MusicBot | Руководство администратора")
        self.c.setSubject("Установка в Windows, команды владельца, настройки, диагностика и восстановление SQLite")

    def begin(self):
        super().start(TAGS[self.n])
        if self.n > 1:
            self.txt(147, 37, "/   Администратор", 11.4, "Medium", DIM)
        self.y = 126

    def finish(self):
        if self.y > 718:
            raise ValueError(f"Page {self.n} requires less text (bottom {self.y:.1f})")
        self.rule(713)
        if self.n == 1:
            self.txt(L, 738, f"Версия бота {VERSION}    /    {date.today():%d.%m.%Y}", 11.5, "Medium", DIM)
        else:
            self.txt(L, 738, "←  Содержание", 11.5, "Medium", BLUE)
            self.link(L, 719, 94, 32, 1)
            if self.n > 2:
                self.txt(216, 738, "Назад", 11.5, "Medium", BLUE, "center")
                self.link(183, 719, 66, 32, self.n-1)
            if self.n < len(TITLES):
                self.txt(326, 738, "Далее  →", 11.5, "Medium", BLUE, "center")
                self.link(285, 719, 82, 32, self.n+1)
        self.txt(R, 738, f"{self.n:02d}   /   {len(TITLES):02d}", 11.5, "Bold", DIM, "right")
        print(f"p{self.n:02d} {self.y:.0f}")
        self.c.showPage()

    def body(self, text, size=13.2, gap=14, color=BODY):
        self.y = self.para(L, self.y, SPAN, text, size, size*1.3, color=color, lines=8) + gap + 5

    def sub(self, title, step=None):
        self.y += 6
        if step is not None:
            self.number(L+12.5, self.y-6, step)
        self.txt(L+(37 if step is not None else 0), self.y, title, 17.7, "Bold", INK,
                 maxw=SPAN-(37 if step is not None else 0))
        self.y += 22

    def code(self, text, font=12.1, gap=13):
        lines = text.strip("\n").splitlines()
        dy = font*1.32
        height = 17 + len(lines)*dy
        y = self.y-8
        self.box(L, y, SPAN, height, DARK, 9)
        for i, line in enumerate(lines):
            color = "#8AE3D1" if line.lstrip().startswith("#") else "#F2F7FF"
            self.txt(L+13, y+10+font+i*dy, line, font, "Mono", color, maxw=SPAN-26)
        self.y = y + height + gap + 5

    def note(self, text, *, warn=False, link=None, size=13.2):
        y = self.y-8
        color, bg = (AMBER, WARM) if warn else (TEAL, MINT)
        # Measure via the same word wrapping used by the guide drawing helpers.
        available = SPAN-32
        lines = []
        line = ""
        for word in text.split():
            if line and width(line+" "+word, size, "Medium") > available:
                lines.append(line)
                line = ""
            line = (line+" "+word).strip()
        lines.append(line)
        dy = size*1.32
        h = 20+dy*len(lines)
        self.box(L,y,SPAN,h,bg,10)
        self.box(L,y+9,3.2,h-18,color,1.4)
        for i,line in enumerate(lines):
            self.txt(L+16, y+10+size+dy*i, line, size, "Medium", color, maxw=available)
        if link:
            self.link(L,y,SPAN,h,link)
        self.y = y+h+22

    def rows(self, data, split=161, size=12.95, mono=False, pad=11):
        for label, desc in data:
            y = self.y-10
            self.rule(y)
            left = self.para(L, y+pad+10, split-10, label, size-.55 if mono else size,
                             size*1.27, "Mono" if mono else "Bold", BLUE if mono else INK, 3)
            right = self.para(L+split, y+pad+10, SPAN-split, desc, size, size*1.3, lines=6)
            self.y = max(left,right)+pad+13
        self.rule(self.y-10)
        self.y += 13

    def options(self, rows):
        self.txt(L,self.y,"ПОЛЕ",10.5,"Bold",BLUE)
        self.txt(L+168,self.y,"ИСХОДНОЕ ЗНАЧЕНИЕ И НАЗНАЧЕНИЕ",10.5,"Bold",BLUE)
        self.y += 21
        for field, description in rows:
            k = field.lower()
            if k in self.documented:
                raise ValueError(f"Duplicate field {k}")
            self.documented.add(k)
            value = self.defaults[k]
            y = self.y-10
            self.rule(y)
            self.txt(L, y+19, field, 12.25, "MonoBold", INK, maxw=160)
            self.txt(L, y+36, value, 11.85, "Medium", BLUE, maxw=160)
            last = self.para(L+168, y+18, 300, description, 12.6, 16.5, lines=3)
            self.y = max(y+36,last)+18
        self.rule(self.y-10)
        self.y += 14

    def cover(self):
        self.begin()
        self.c.saveState()
        p = self.c.beginPath()
        p.rect(0, H-200, W, 200)
        self.c.clipPath(p, stroke=0)
        self.c.linearGradient(0, H, W, H-210, [HexColor("#3830A7"), HexColor("#204FBE"), HexColor("#0877A5")], extend=True)
        self.c.restoreState()
        self.disc(55,42,20,WHITE)
        self.logo(36,23,38)
        self.txt(85,46,"MUSICBOT     /     WINDOWS",12,"Bold",WHITE)
        self.txt(35,108,"Руководство",36,"Heavy",WHITE)
        self.txt(35,151,"администратора",36,"Heavy",WHITE)
        self.txt(37,180,"Установка, управление и восстановление бота",14,"Medium",WHITE)
        self.box(409,62,93,73,"#142F62",11)
        for i in range(3):
            self.disc(422+9*i,74,2.4,"#7FDCCA")
        self.path([(423,92),(435,103),(423,114)],WHITE,3.6)
        self.path([(444,114),(466,114)],"#7FDCCA",3.6)
        self.txt(L,233,"С чего начать",22,"Bold",INK)
        self.para(L,258,SPAN,"Для первой установки пройдите страницы 2-5. Чтобы перейти к нужному разделу, нажмите на его название.",13.4,18,lines=2)
        for i, title in enumerate(TITLES[1:],2):
            y = 296+(i-2)*31.5
            self.rule(y)
            self.txt(L, y+21, f"{i:02d}", 12.8, "Bold", BLUE)
            self.txt(76, y+21, title, 13.7, "Medium", INK, maxw=272)
            self.txt(482, y+21, TAGS[i-1], 11.6, "Regular", DIM, "right")
            self.path([(494,y+12),(498,y+16),(494,y+20)],BLUE,1.6)
            self.link(L,y,SPAN,31.5,i)
        self.finish()

    def install(self):
        self.begin()
        self.body("MusicBot получает ссылку в Telegram и возвращает MP3. Нужны сеть, место для временных файлов и права записи в папку данных.")
        self.sub("Подготовьте компьютер", 1)
        self.body("Установите Python 3.10 или новее и сборку FFmpeg с ffprobe и кодером libmp3lame. Добавьте папку bin в PATH и откройте новое окно PowerShell в корне проекта, рядом с config.toml.")
        self.code(r"""py -3.10 --version
ffmpeg -version
ffprobe -version
ffmpeg -hide_banner -encoders | Select-String libmp3lame""")
        self.body("Проверьте версии и наличие кодера. Если py недоступен, вместо py -3.10 введите & 'C:/путь/python.exe' с реальным путём к Python.")
        self.sub("Установите зависимости", 2)
        self.code(r"""py -3.10 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements-dev.txt
& $python -m pip check
& $python scripts\verify_release.py""")
        self.body("Проверьте «No broken requirements found» и отчёт output/defense/README.md. Нужны оба набора без пропусков и от 90% строк в каждом модуле. Для тестов нужны FFmpeg и ffprobe в PATH.")
        self.sub("Создайте локальный файл настроек", 3)
        self.code(r"""if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad.exe .env""")
        self.note("Существующий .env сохранится. Выполняйте команды из корня проекта. В новом окне PowerShell заново задайте $python.")
        self.finish()

    def access(self):
        self.begin()
        self.sub("Заполните .env", 1)
        self.body("Получите токен у @BotFather. Замените пример в угловых скобках целиком и укажите свой числовой Telegram ID.")
        self.code("""BOT_TOKEN=<токен от BotFather>
OWNER_ID=123456789
JAMENDO_CLIENT_ID=""")
        self.body("Client ID выдаёт devportal.jamendo.com. Без ключа Jamendo отключён. Сохраните .env в UTF-8 без BOM и расширения .txt.")
        self.note("Если ID неизвестен, на закрытом стенде задайте OWNER_ID=0. Запустите бота, примите условия и отправьте тестовую ссылку. Найдите свой ID после «принята от» в bot.log. Сверьте его, внесите в .env и перезапустите бота.", link=4)
        self.sub("Проверьте config.toml", 2)
        self.body("Отредактируйте существующие строки по образцу. Подставьте свои рабочие адреса. Токен и ключ Jamendo в этом файле запрещены.")
        self.code('''owner_contact = "/contact"
terms_url = "https://example.org/terms"
privacy_url = "https://example.org/privacy"
user_agent = "MusicBot/0.1 (+https://t.me/YourBot)"''')
        self.body("В окружении и .env пишите WORKERS, в config.toml пишите workers. После правок перезапустите процесс. Слева указан высший приоритет.")
        self.box(L, self.y-7, SPAN, 39, PALE, 8)
        self.txt(W/2,self.y+18,"Окружение    →    .env    →    config.toml    →    Значения в коде",13,"Bold",BLUE,"center",SPAN-16)
        self.y += 46
        self.note("Не передавайте .env вместе с проектом. При утечке замените токен через @BotFather, обновите настройки и перезапустите бота.", warn=True)
        self.finish()

    def first_run(self):
        self.begin()
        self.body("Проверяйте на тестовом боте. Убедитесь, что тот же токен не используется Планировщиком или на другом компьютере.")
        self.sub("Проверьте настройки без подключения", 1)
        self.code(r"""$python = '.\.venv\Scripts\python.exe'
@'
from musicbot.config import load_settings
s = load_settings()
print('Owner enabled:', s.owner_id > 0)
print('Database:', s.db_path)
'@ | & $python -""")
        self.body("Проверьте путь к базе. При False команды владельца и уведомления отключены. Бот проверит токен при подключении к Telegram.")
        self.sub("Запустите бота в консоли", 2)
        self.code(r""".\.venv\Scripts\python.exe -m musicbot""")
        self.body("Дождитесь строки «Бот @… запущен» и начала приёма сообщений. Оставьте окно открытым. Для диагностики откройте второе окно.")
        self.sub("Проверьте личный чат", 3)
        self.rows([
            ("Владелец", "Отправьте /start, примите условия и вызовите /stats. Должны появиться очередь и три сводки."),
            ("Пользователь", "Справа от «Истории» видна кнопка «Подать жалобу». У владельца на её месте «Статистика»."),
            ("Пробная загрузка", "Отправьте ссылку на свой небольшой WAV или FLAC. Прослушайте MP3 и проверьте повтор через /history."),
        ],split=143,size=12.8,pad=7)
        self.note("Перед настройкой автозапуска дождитесь пустой очереди и нуля активных задач в /stats. Нажмите Ctrl+C и дождитесь остановки.",link=5)
        self.finish()

    def scheduler(self):
        self.begin()
        self.body("При входе пользователя в Windows Планировщик запускает pythonw.exe без окна. Бот работает и от батареи, пока компьютер включён и есть сеть.")
        self.sub("Зарегистрируйте задачу MusicBot")
        self.body("Остановите ручной запуск. Нужны .env и .venv\\Scripts\\pythonw.exe. Проверьте имя задачи. Установка заменит задачу с тем же именем.")
        self.code(r"""powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1
Start-ScheduledTask -TaskName MusicBot
Get-ScheduledTask -TaskName MusicBot | Select-Object TaskName,State""",font=11.15)
        self.body("При Running проверьте /stats. После переноса проекта повторите установку из новой папки. С Bypass запускайте только проверенные скрипты.")
        self.sub("Перезапустите после изменения настроек")
        self.body("Проверьте в /stats, что никто не ждёт и нет активных загрузок. Остановите задачу и проверьте её состояние.")
        self.code("""Stop-ScheduledTask -TaskName MusicBot
Get-ScheduledTask -TaskName MusicBot | Select-Object State""")
        self.body("При состоянии Ready запустите задачу и проверьте /stats. Для ручного режима используйте команду со стр. 4.")
        self.code("Start-ScheduledTask -TaskName MusicBot")
        self.sub("Отключите автозапуск")
        self.code(r"powershell -ExecutionPolicy Bypass -File scripts\uninstall_autostart.ps1",font=11.15)
        self.note("Скрипт остановит задачу и удалит её из Планировщика. Проект и база останутся. Прерванные запросы придётся повторить.", warn=True)
        self.finish()

    def settings_access(self):
        self.begin()
        self.body("На страницах 6-8 перечислены все 27 полей. Синим показаны значения из кода до загрузки файлов. Для строк в TOML используйте кавычки, для чисел пишите только цифры.")
        self.options([
            ("BOT_TOKEN", "Строка, обязательна. Токен вашего бота. Допустим только в .env или окружении."),
            ("OWNER_ID", "Числовой ID одного владельца в Telegram. Значение 0 отключает команды и уведомления."),
            ("owner_contact", "Строка с контактом для обращений. Если заполнена, видна в /help даже при блокировке."),
            ("terms_url", "Полный адрес опубликованных условий. Ссылка появится в сообщении перед их принятием."),
            ("privacy_url", "Адрес политики конфиденциальности. Пустое поле скрывает ссылку из приветствия."),
            ("JAMENDO_CLIENT_ID", "Ключ приложения Jamendo в .env или окружении. Без него источник не появится в меню."),
            ("user_agent", "Строка для HTTP-запросов к источникам. Для Wikimedia укажите контакт или адрес бота."),
            ("streaming_blocklist", "Список доменов защищённых сервисов. В TOML задайте массив строк, в .env разделяйте запятыми."),
        ])
        self.body("Исходный список доменов", 13.1, 10, INK)
        self.para(L,self.y,SPAN,", ".join(self.blocked),12.5,17,"Mono",DIM,2)
        self.y += 44
        self.note("OWNER_ID из .env имеет приоритет над owner_id из TOML. Если в .env остался 0, проверьте ID владельца перед запуском.")
        self.finish()

    def settings_files(self):
        self.begin()
        self.body("Отдельно проверяются размер исходника и размер MP3 перед отправкой. Ограничение длительности применяется при конвертации. Готовый MP3 сохраняет исходный аудиопоток.")
        self.options([
            ("max_file_bytes", "Максимум байтов в готовом MP3. При превышении бот откажет без снижения битрейта."),
            ("max_source_mb", "Лимит исходника в МиБ (1 048 576 байт). В чате единица обозначена как МБ."),
            ("max_duration_min", "Лимит для конвертации в минутах. Ровно 34 минуты допустимы при исходной настройке."),
            ("mp3_bitrate", "Битрейт MP3 в виде строки. При «192k» кодер использует 192 кбит/с."),
            ("workers", "Число одновременно выполняемых задач, целое от 1. При 2 сеть обслуживает два задания."),
            ("queue_max", "Максимум ожидающих задач, целое от 1. Когда свободных мест нет, бот сообщит о занятости."),
            ("ffmpeg_path", "Имя программы в PATH или полный путь к ffmpeg.exe. Обработка звука и обложек."),
            ("ffprobe_path", "Имя в PATH или полный путь к ffprobe.exe. Определяет формат и длительность записи."),
            ("ffmpeg_timeout_s", "Таймаут каждого запуска утилиты в секундах. Ожидание свободного места в него не входит."),
        ])
        self.note("Пример пути в TOML для Windows. Задайте ffmpeg_path = \"C:/ffmpeg/bin/ffmpeg.exe\". Так же укажите ffprobe_path.")
        self.finish()

    def settings_limits(self):
        self.begin()
        self.body("Для всех интервалов и лимитов выбирайте положительные целые значения. Число дополнительных попыток можно установить в 0.")
        self.options([
            ("rate_per_min", "Запросов от пользователя за последние 60 с. Квота проверяется до разбора источника."),
            ("rate_per_day", "Лимит запросов за скользящие 24 часа. Смена календарной даты не обнуляет счётчик."),
            ("violations_per_hour", "Порог нарушений за час. Учитываются E-RATE, E-BUSY и E-QUEUE-FULL при приёме ссылки."),
            ("auto_ban_minutes", "Срок автоматической блокировки в минутах. Применяется при достижении порога нарушений."),
            ("connect_timeout_s", "Сколько секунд ждать установления соединения с сервером источника."),
            ("download_timeout_s", "Общий срок скачивания аудио в секундах вместе с повторными попытками."),
            ("download_retries", "Дополнительные попытки при временном сбое. При 3 повторах всего до 4 попыток."),
            ("data_dir", "Папка базы, журналов, блокировки и временных файлов. Относительный путь считается от рабочей папки процесса."),
            ("log_retention_days", "Срок истории, задач и событий лимитов в днях. Также задаёт число архивов bot.log. Подробности на стр. 11."),
            ("log_level", "Уровень журнала. Для диагностики подойдёт DEBUG, для обычной работы INFO. Есть также WARNING, ERROR и CRITICAL."),
        ])
        self.finish()

    def commands(self):
        self.begin()
        self.body("Вводите команды в личном чате с аккаунта OWNER_ID. Замените учебные ID и домен. Перед отправкой проверьте адресата.")
        self.rows([
            ("/stats", "Показывает очередь и показатели работы. Этот же отчёт открывается кнопкой «Статистика»."),
            ("/ban 123456789 2", "Блокирует на 2 часа. Укажите положительное число часов. Сверьте ID и срок в ответе."),
            ("/ban 123456789", "Без срока или при значении 0 блокировка действует бессрочно."),
            ("/unban 123456789", "Снимает блокировку. Если ограничения не было, бот сообщит об этом."),
            ("/ban_domain files.example", "Блокирует домен и все его поддомены. Указывайте только имя хоста, без пути к треку."),
            ("/unban_domain files.example", "Снимает этот запрет. Блокировка родительского домена может остаться."),
        ],split=203,size=12.5,mono=True,pad=9)
        self.sub("Как обработать обращение")
        self.body("Кнопка «Подать жалобу» и /contact передают вам текст и Telegram ID. Сверьте ссылку и время с журналом. Блокировка домена затронет всех.")
        self.body("Запишите основание, срок и результат. При ошибке снимите запрет и повторите проверку с тестовой учётной записью.")
        self.note("Блокировка сразу прерывает связанные задачи, в том числе в очереди. Справка остаётся доступной. После снятия ограничения нужно заново отправить ссылку.",warn=True)
        self.finish()

    def stats(self):
        self.begin()
        self.body("Нажмите «Статистика» или отправьте /stats. Под текущей нагрузкой идут сводки за 24 часа, за 7 дней и за весь доступный срок.")
        self.box(L,self.y-7,SPAN,154,PALE,12)
        self.txt(L+16,self.y+15,"ПРИМЕР ОТЧЁТА",11.1,"Bold",BLUE)
        self.txt(L+16,self.y+39,"Очередь  1     /     В работе  2",15,"Bold",INK)
        self.txt(L+16,self.y+62,"Отправлено за 7 суток, от старых к новым",12.8,"Medium",DIM)
        for i,n in enumerate([1,0,3,2,5,2,8]):
            self.box(L+16+i*63,self.y+73,56,33,WHITE if i<6 else BLUE,6)
            self.txt(L+44+i*63,self.y+95,str(n),15,"Bold",BLUE if i<6 else WHITE,"center")
        self.txt(L+16,self.y+129,"За 24 часа     /     Отправлено 8     /     С ошибкой 2     /     Успех 80%",13.2,"Bold",INK,maxw=438)
        self.y += 173
        self.body("Успех = 8 / (8 + 2) × 100% = 80%. Отказы, прерванные задачи и списки альбомов исключены. Без отправок и ошибок бот показывает прочерк.")
        self.rows([
            ("Задачи и люди", "Число запросов и уникальных пользователей. Один человек может создать несколько задач."),
            ("Семь чисел", "Отправки по времени завершения за 7 периодов по 24 часа. Сводки берут время создания задач."),
            ("Время и объём", "Среднее ожидание, время обработки, сумма минут и МБ учитывают только успешные задачи."),
            ("Коды и источники", "Причины сбоев и отказов, а также пять наиболее частых источников по числу задач."),
        ],split=142,size=12.75,pad=8)
        self.body("Если ожидание растёт, сравните размер очереди и время обработки с предыдущим отчётом. При росте ошибок проверьте их коды на стр. 12.")
        self.sub("Как уменьшить нагрузку на ноутбук")
        self.body("При workers = 2 загрузки идут параллельно. FFmpeg и ffprobe запускаются по очереди. Для меньшей нагрузки задайте workers = 1 и перезапустите бота. Ожидание может вырасти. Сохраните mp3_bitrate = \"192k\".")
        self.finish()

    def logs(self):
        self.begin()
        self.body("Если бот не отвечает, запишите время и проверьте оба журнала. Команды ниже рассчитаны на data_dir = \"data\". При другом пути замените data только в строке с bot.log.")
        self.code(r"""Get-Content .\data\logs\bot.log -Encoding UTF8 -Tail 40
Get-Content .\data\logs\startup.log -Encoding UTF8 -Tail 20""")
        self.body("В bot.log найдите номер job и строки до ошибки. При работе без окна ранние ошибки конфигурации и блокировки попадают в startup.log. Если ошибок ещё не было, этот файл может отсутствовать.")
        self.sub("Как реагировать на уведомления")
        self.rows([
            ("Нет утилит", "Проверьте ffmpeg и ffprobe, пути в config.toml. Перезапустите бота и отправьте тестовый WAV."),
            ("Сбой обработки", "Найдите job по времени и коду. Проверьте свободное место и повторите опыт на короткой тестовой записи."),
            ("Ошибка хранения", "Проверьте диск и права записи в data_dir. Сохраните копию базы до любых попыток восстановления."),
            ("Связь восстановлена", "После простоя от 5 минут проверьте длительность, сетевое подключение и ответ на /stats."),
            ("Аварийный запуск", "В bot.log найдите первую ошибку перед перезапуском. Убедитесь, что бот снова отвечает."),
        ],split=151,size=12.6,pad=7)
        self.body("Однотипные оповещения приходят не чаще раза в 5 минут. При ошибке бот пробует снова через минуту. На выключенном ПК оповещений нет.")
        self.note("Каждые 10 минут бот чистит старые задачи, события и неактивные папки старше часа. При старте очищаются все оставшиеся папки в tmp. Проверяйте возраст архивов bot.log и размер startup.log.",warn=True)
        self.finish()

    def trouble(self):
        self.begin()
        self.body("Для ошибки запуска в консоли проверьте $LASTEXITCODE сразу после завершения процесса. Коды отдельных загрузок видны в bot.log и /stats.")
        self.rows([
            ("Выход 2", "Исправьте конфигурацию или токен. Проверьте .env, окружение и имена полей."),
            ("Выход 3", "Найдите второй процесс в Планировщике или консоли. Удалять файл bot.lock не нужно."),
            ("E-URL-NONE\nE-URL-INVALID", "Нужен доступный извне URL файла или записи с http или https длиной до 2048 символов."),
            ("E-URL-BLOCKED\nE-BANNED", "Проверьте блокировки. Пользователю доступны «Справка» и «Подать жалобу»."),
            ("E-SRC-UNSUPPORTED\nE-SRC-PROTECTED", "Сверьте /sources и доступность Jamendo. Защищённые сервисы отклоняются по правилам бота."),
            ("E-SRC-MULTI\nE-SRC-NO-DOWNLOAD", "Нужна запись или альбом с разрешением на скачивание. Плейлисты не подходят."),
            ("E-SIZE-SOURCE\nE-SIZE-FILE\nE-DUR-LONG", "Сопоставьте размер исходника, готового MP3 и длительность с лимитами на стр. 7. Предложите более короткую запись."),
            ("E-FMT / E-CV-FAIL", "Убедитесь, что ссылка ведёт на аудио. Проверьте ffprobe, FFmpeg, кодер и время обработки."),
            ("E-DL-FAIL\nE-SEND-FAIL", "Проверьте источник, сеть и чат. Перед повтором убедитесь, что файл ещё не пришёл."),
            ("E-RATE / E-BUSY\nE-QUEUE-FULL", "При лимите подождите указанное время. При занятой очереди дождитесь свободного места."),
            ("E-RESTART\nE-INTERNAL", "При перезапуске запрос нужно повторить. При внутреннем сбое проверьте журнал, диск и повторяемость ошибки."),
        ],split=152,size=12.3,mono=True,pad=4.25)
        self.note("Автоповтор при сбое идёт через 5, 15, 30, 60, 120 и далее 300 с. При выходе с кодом 2 или 3 исправьте причину и запустите бота заново.")
        self.finish()

    def backup(self):
        self.begin()
        self.body("Перед обновлением или переносом дождитесь нулевой нагрузки в /stats и остановите бота. Пути ниже указаны для data_dir = \"data\".")
        self.sub("Создайте снимок базы")
        self.body("SQLite хранит часть изменений в журнале WAL. Вставьте весь блок в PowerShell, чтобы включить их в копию. Для другого пути измените src.")
        self.code(r"""@'
import sqlite3
from datetime import datetime
from pathlib import Path
from shutil import copy2
src = Path("data/bot.sqlite3").resolve()
stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
dest = Path("data/backups") / stamp
dest.mkdir(parents=True)
db = sqlite3.connect(src.as_uri() + "?mode=ro", uri=True)
out = sqlite3.connect(dest / "bot.sqlite3")
db.backup(out)
check = out.execute("PRAGMA integrity_check").fetchall()
print(check, dest.resolve())
out.close()
db.close()
if check != [("ok",)]: raise SystemExit("Invalid backup")
copy2("config.toml", dest / "config.toml")
'@ | .\.venv\Scripts\python.exe -""",font=11.5)
        self.sub("Проверьте и сохраните результат")
        self.body("Проверьте вывод [('ok',)] и отсутствие ошибок. Запишите версию проекта. Перенесите bot.sqlite3 и config.toml из новой папки на отдельный носитель. После обслуживания запустите бота и проверьте /stats.")
        self.note("В базе есть ID, ссылки и блокировки. Храните секреты отдельно. Не публикуйте .env, копии и журналы. Следите за сроком хранения.",warn=True)
        self.finish()

    def restore(self):
        self.begin()
        self.body("Остановите бота. Сохраните текущую версию, настройки и папку данных. Подготовьте код версии на дату копии и доступ к секретам.")
        self.sub("Разверните базу в новой папке",1)
        self.body("Замените src путём к папке проверенной копии. Папка data/restore-01 должна быть новой.")
        self.code(r"""@'
import sqlite3
from pathlib import Path
from shutil import copy2
src = Path("data/backups/20261227-120000")
dest = Path("data/restore-01")
dest.mkdir(parents=True)
file = dest / "bot.sqlite3"
copy2(src / file.name, file)
db = sqlite3.connect(file.resolve().as_uri()+"?mode=ro", uri=True)
print(db.execute("PRAGMA integrity_check").fetchall())
print("Jobs:", db.execute("SELECT count(*) FROM jobs").fetchone())
db.close()
'@ | .\.venv\Scripts\python.exe -""",font=11.45)
        self.sub("Проверьте путь и результат",2)
        self.body("Проверьте [('ok',)] и число задач. Сверьте config.toml с копией. Задайте data_dir = \"data/restore-01\". Проверьте путь по инструкции на стр. 4. Учтите приоритет DATA_DIR в окружении и .env.")
        self.body("Запустите одну копию. Проверьте /stats, язык, историю и блокировки. Выполните пробную загрузку. После отката к снимку более поздние записи отсутствуют, а прерванные задачи могут вызвать уведомления.")
        self.note("При ошибке остановите процесс. Верните прежние версию кода, настройки и путь к базе. Не смешивайте файлы -wal и -shm разных копий. Запустите прежнюю версию и проверьте /stats.",warn=True)
        self.finish()

    def build(self):
        self.cover()
        self.install()
        self.access()
        self.first_run()
        self.scheduler()
        self.settings_access()
        self.settings_files()
        self.settings_limits()
        self.commands()
        self.stats()
        self.logs()
        self.trouble()
        self.backup()
        self.restore()
        assert self.documented == set(self.defaults)
        assert self.n == len(TITLES)
        self.c.save()
        print(self.output)


if __name__ == "__main__":
    register_fonts()
    pdfmetrics.registerFont(TTFont("Mono", str(FONT_DIR / "consola.ttf")))
    pdfmetrics.registerFont(TTFont("MonoBold", str(FONT_DIR / "consolab.ttf")))
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    dest.mkdir(parents=True, exist_ok=True)
    AdminGuide(dest).build()

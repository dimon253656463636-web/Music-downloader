"""Generate MusicBot user guides on Windows, with Python 3.11+ and ReportLab.

Run from the project root with python scripts/build_user_guides.py.
The bot need not be running. This script never opens .env or the user database.
"""
from __future__ import annotations

import ast
import math
import os
import sys
import tomllib
from datetime import date
from pathlib import Path

from reportlab.graphics.barcode import qrencoder
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
BOT = ROOT / "musicbot"
OUT = ROOT / "output" / "pdf"
FONT_DIR = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
HANDLE = "@MuSicPaD1bot"
URL = "https://t.me/" + HANDLE[1:]
W, H, L, R = 540, 764, 36, 504
SPAN = R - L
INK, BODY, DIM = "#112745", "#253F60", "#415C7D"
BLUE, PALE, RULE, WHITE = "#234EC9", "#E9F2FF", "#CCDDF1", "#FFFFFF"
TEAL, MINT = "#086657", "#E7F6F1"


def source_constant(filename, name):
    """Read simple constants without importing the bot or its dependencies."""
    for node in ast.parse((BOT / filename).read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise KeyError(name)


VERSION = source_constant("__init__.py", "__version__")
ROWS = source_constant("keyboards.py", "USER_ROWS")
PER_PAGE = source_constant("keyboards.py", "TRACKS_PER_PAGE")
SETTINGS = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8-sig"))
DAYS = SETTINGS["log_retention_days"]


def width(text, size, font="Regular"):
    return pdfmetrics.stringWidth(text, font, size)


def register_fonts():
    for name, stem in [("Regular", "segoeui"), ("Medium", "seguisb"), ("Bold", "segoeuib"), ("Heavy", "seguibl")]:
        pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / (stem + ".ttf"))))


class Guide:
    def __init__(self, lang, folder):
        self.lang = lang
        self.ru = lang == "ru"
        self.msg = tomllib.loads((BOT / "locales" / f"{lang}.toml").read_text(encoding="utf-8"))
        self.buttons = {k: v.partition(" ")[2] for k, v in self.msg["buttons"].items() if k != "placeholder"}
        self.output = folder / f"MusicBot_User_Guide_{lang.upper()}.pdf"
        self.c = Canvas(str(self.output), pagesize=(W, H), pageCompression=1, lang=lang)
        self.c.setAuthor("MusicBot")
        self.c.setCreator("MusicBot")
        self.c.setTitle("MusicBot | " + self.t("Руководство пользователя", "User guide"))
        self.c.setSubject(self.t("Как получить MP3 в Telegram, выбрать трек и повторить загрузку",
                                 "How to get an MP3 in Telegram, pick a track and download it again"))
        self.titles = [
            self.t("Первый трек в Telegram", "Your first track in Telegram"),
            self.t("Меню и выбор языка", "Menu and language"),
            self.t("Как получить MP3 по ссылке", "Get an MP3 from a link"),
            self.t("Выбор трека и ход загрузки", "Pick a track and follow progress"),
            self.t("Как скачать трек повторно", "Download a track again"),
            self.t("Лимиты и решение проблем", "Limits and troubleshooting"),
        ]
        self.n = 0

    def t(self, ru, en):
        return ru if self.ru else en

    def box(self, x, y, w, h, fill, radius=0):
        self.c.setFillColor(HexColor(fill))
        self.c.roundRect(x, H-y-h, w, h, radius, fill=1, stroke=0)

    def disc(self, x, y, r, color):
        self.c.setFillColor(HexColor(color))
        self.c.circle(x, H-y, r, stroke=0, fill=1)

    def path(self, points, color, weight=1, fill=False):
        c = self.c
        c.setStrokeColor(HexColor(color))
        c.setFillColor(HexColor(color))
        c.setLineWidth(weight)
        c.setLineCap(1)
        c.setLineJoin(1)
        p = c.beginPath()
        p.moveTo(points[0][0], H-points[0][1])
        for x, y in points[1:]:
            p.lineTo(x, H-y)
        if fill:
            p.close()
        c.drawPath(p, stroke=not fill, fill=fill)

    def rule(self, y, x=L, end=R):
        self.path([(x, y), (end, y)], RULE, .85)

    def txt(self, x, y, text, size=14, font="Regular", color=BODY, anchor="left", maxw=None):
        actual = width(text, size, font)
        if maxw is not None and actual > maxw + .1:
            raise ValueError(f"{self.lang} p{self.n} y{y} width {actual:.1f} > {maxw}: {text}")
        missing = set(map(ord, text)) - pdfmetrics.getFont(font).face.charWidths.keys()
        if missing:
            raise ValueError(f"Unsupported characters {missing} in {text}")
        x -= {"left": 0, "center": .5, "right": 1}[anchor] * actual
        assert 0 <= x <= x+actual <= W and 0 < y < H, text
        self.c.setFillColor(HexColor(color))
        self.c.setFont(font, size)
        self.c.drawString(x, H-y, text)

    def para(self, x, y, w, text, size=14, lead=19, font="Regular", color=BODY, lines=3):
        result = []
        for paragraph in text.split("\n"):
            line = ""
            for word in paragraph.split():
                test = (line + " " + word).strip()
                if line and width(test, size, font) > w:
                    result.append(line)
                    line = word
                else:
                    line = test
            result.append(line)
        if len(result) > lines:
            raise ValueError(f"{self.lang} p{self.n} y{y} needs {len(result)}/{lines}: {result}")
        for i, line in enumerate(result):
            self.txt(x, y+i*lead, line, size, font, color, maxw=w)
        return y + (len(result)-1)*lead

    def link(self, x, y, w, h, page=None):
        area = (x, H-y-h, x+w, H-y)
        if page is None:
            self.c.linkURL(URL, area, relative=0, thickness=0)
        else:
            self.c.linkRect("", "page"+str(page), area, relative=0, thickness=0)

    def logo(self, x, y, size):
        c = self.c
        c.saveState()
        clip = c.beginPath()
        clip.circle(x+size/2, H-y-size/2, size/2)
        c.clipPath(clip, stroke=0)
        c.drawImage(str(ROOT / "assets/avatar.png"), x, H-y-size, size, size, mask="auto")
        c.restoreState()

    def heading(self, y, text):
        self.txt(L, y, text, 20, "Bold", INK, maxw=SPAN)

    def start(self, tag=None):
        self.n += 1
        key = f"page{self.n}"
        self.c.bookmarkPage(key)
        title = self.titles[self.n-1]
        self.c.addOutlineEntry(title, key)
        if self.n > 1:
            self.logo(L, 20, 25)
            self.txt(L+33, 38, "MusicBot", 14.5, "Bold", INK)
            self.txt(R, 37, tag.upper(), 11, "Bold", BLUE, "right")
            self.rule(57)
            size = min(28, SPAN / width(title, 1, "Bold"))
            self.txt(L, 96, title, size, "Bold", INK, maxw=SPAN)
            self.link(L, 15, 112, 36, 1)

    def end(self):
        self.rule(713)
        if self.n == 1:
            day = date.today().strftime("%d.%m.%Y")
            info = self.t(f"Версия бота {VERSION}    /    Обновлено {day}", f"Bot version {VERSION}    /    Updated {date.today():%d %b %Y}")
            self.txt(L, 738, info, 11, "Medium", DIM)
        else:
            self.txt(L, 738, self.t("←  К началу", "←  Contents"), 11.5, "Medium", BLUE)
            self.link(L-3, 716, 106, 35, 1)
            self.txt(W/2, 738, HANDLE, 11.5, "Medium", BLUE, "center")
            self.link(W/2-58, 717, 116, 32)
        self.txt(R, 738, f"{self.n:02d}   /   {len(self.titles):02d}", 11.5, "Bold", DIM, "right")
        self.c.showPage()

    def qr(self, x, y, size):
        code = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.M)
        code.addData(URL)
        code.make()
        n = code.getModuleCount()
        d = size / (n+8)
        self.box(x, y, size, size, WHITE, 10)
        # Join neighbouring modules so the QR stays crisp under zoom.
        for i in range(n):
            j = 0
            while j < n:
                if not code.isDark(i, j):
                    j += 1
                    continue
                j0 = j
                while j < n and code.isDark(i, j):
                    j += 1
                self.box(x+(4+j0)*d, y+(4+i)*d, (j-j0)*d+.05, d+.05, "#0B1C3A")
        self.link(x, y, size, size)

    def number(self, x, y, num):
        self.disc(x, y, 12.5, BLUE)
        self.txt(x, y+4.4, str(num), 13.5, "Bold", WHITE, "center")

    def key(self, x, y, w, h, label, selected=False, fontsize=13, color=None):
        self.box(x, y, w, h, BLUE if selected else WHITE, 6)
        self.txt(x+w/2, y+h/2+fontsize*.35, label, fontsize, "Medium", color or (WHITE if selected else INK), "center", w-10)

    def nav(self, x, y, w, label):
        part = (w-10)/3
        for i in range(3):
            left = x+i*(part+5)
            self.key(left, y, part, 28, label if i == 1 else "", fontsize=12, color=BLUE)
            if i != 1:
                dx = 1 if i == 2 else -1
                mid = left+part/2
                self.path([(mid-3*dx,y+9),(mid+3*dx,y+14),(mid-3*dx,y+19)], BLUE, 2)

    def first(self):
        self.start()
        t = self.t
        c = self.c
        c.saveState()
        clip = c.beginPath()
        clip.rect(0, H-191, W, 191)
        c.clipPath(clip, stroke=0)
        c.linearGradient(0,H,W,H-190,[HexColor("#3830A7"),HexColor("#204FBE"),HexColor("#0877A5")],extend=True)
        c.restoreState()
        self.disc(54, 40, 19.5, WHITE)
        self.logo(36, 22, 36)
        self.txt(84, 44, t("РУКОВОДСТВО ПОЛЬЗОВАТЕЛЯ", "USER GUIDE"), 11.5, "Bold", WHITE)
        self.txt(35, 105, "MusicBot", 47, "Heavy", WHITE)
        self.txt(L+1, 133, t("Аудио по ссылке в формате MP3", "Turn an audio link into an MP3"), 16.5, "Medium", WHITE)
        self.txt(L+1, 158, HANDLE, 14, "Bold", WHITE)
        self.path([(L+1,161),(L+1+width(HANDLE,14,"Bold"),161)], WHITE, .6)
        self.link(31, 137, 138, 30)
        self.qr(387, 24, 117)
        self.txt(445.5, 158, t("Открыть в Telegram", "Open in Telegram"), 11.5, "Medium", WHITE, "center")
        self.link(380, 143, 131, 20)
        for i in range(109):
            h = 2.0 + 8.2*abs(math.sin(i*.34+.2))*(.55+.45*math.cos(i*.132))
            self.path([(i*5,179-h),(i*5,179+h)], "#72C9EB" if i%11==0 else "#579BE4", 2.15)
        self.txt(L, 230, self.titles[0], 25, "Bold", INK)
        steps = [
            (t("Откройте личный чат", "Open a private chat"),
             t("Нажмите на имя бота вверху или отсканируйте QR-код. В Telegram нажмите «Запустить». В группах бот не отвечает.",
               "Tap the bot’s name above or scan the QR code. Tap Start in Telegram. MusicBot only responds in private chats.")),
            (t("Прочитайте условия", "Read the terms"),
             t("Если вы согласны, нажмите «Принимаю условия». Скачивайте только те записи, на которые у вас есть права или разрешение.",
               "If you agree, tap “I accept the terms”. Only download audio you own or have permission to download.")),
            (t("Отправьте одну ссылку", "Send one link"),
             t("Вставьте ссылку в поле сообщения и нажмите «Отправить». Если вы прислали её до принятия условий, отправьте ещё раз. В альбоме выберите один трек.",
               "Paste the link into the message field and tap Send. If you sent it before accepting the terms, send it again. For an album, pick one track.")),
        ]
        for n, ((heading, desc), y) in enumerate(zip(steps, (265, 342, 419)), 1):
            self.number(50, y-5, n)
            self.txt(76, y, heading, 16, "Bold", INK)
            self.para(76, y+21, 428, desc, 13.55, 18, lines=2 if n<3 else 3)
        self.txt(L, 503, t("СОДЕРЖАНИЕ", "CONTENTS"), 11, "Bold", BLUE)
        for n, label in enumerate(self.titles[1:], 2):
            y = 516 + (n-2)*37
            self.rule(y)
            self.txt(L, y+24, f"{n:02d}", 13, "Bold", BLUE)
            self.txt(L+41, y+24, label, 14, "Medium", INK)
            self.path([(R-10,y+14),(R-5,y+19),(R-10,y+24)], BLUE, 1.7)
            self.link(L, y, SPAN, 37, n)
        self.end()

    def icon(self, key, x, y):
        if key == "history":
            self.disc(x, y, 7.7, "#5F819A")
            self.disc(x, y, 6.2, WHITE)
            self.path([(x-4,y),(x,y),(x,y-4.5)], INK, 1.5)
        elif key == "complaint":
            self.path([(x-4,y+7),(x-4,y-7)],INK,1.6)
            self.path([(x-4,y-7),(x+7,y-3),(x-4,y+1.5)],"#CF3544",fill=True)
        elif key == "help":
            self.txt(x, y+5.7, "?", 17, "Heavy", "#CF3544", "center")
        elif key == "sources":
            self.disc(x-4.5,y+5,2.55,BODY)
            self.disc(x+4,y+3,2.55,BODY)
            self.path([(x-2.7,y+5),(x-2.7,y-4.8),(x+5.8,y-7),(x+5.8,y+3)],BODY,1.75)
            self.path([(x-2.7,y-3.2),(x+5.8,y-5.4)],BODY,1.4)
        elif key == "lang":
            self.disc(x,y,7.6,"#0082C6")
            self.disc(x,y,6.25,WHITE)
            self.c.setStrokeColor(HexColor("#0082C6"))
            self.c.setLineWidth(1.1)
            self.c.ellipse(x-3,H-y-7,x+3,H-y+7,stroke=1,fill=0)
            for dy in (-2.4,2.4):
                self.path([(x-6.5,y+dy),(x+6.5,y+dy)],"#0082C6",1.05)
        elif key == "about":
            self.box(x-7, y-7, 14, 14, "#376EA6", 2)
            self.txt(x, y+4.5, "i", 12.5, "Bold", WHITE, "center")

    def menu(self):
        t = self.t
        self.start(t("Управление", "Controls"))
        self.para(L,125,SPAN,t("Меню доступно и во время загрузки. Если кнопки скрыты, нажмите значок клавиатуры рядом с полем сообщения.",
                                "You can use the menu during a download. If the buttons are hidden, tap the keyboard icon next to the message field."),lines=2)
        self.box(L,165,SPAN,160,PALE,13)
        self.box(48,176,444,33,WHITE,15)
        self.txt(63,198,self.msg["buttons"]["placeholder"],13,"Regular",DIM)
        self.disc(475,192.5,12,BLUE)
        self.path([(467,192),(482,186),(478,199),(474,194),(479,189),(472,193)],WHITE,fill=True)
        assert len(ROWS)==3, "Update the panel dimensions for this menu"
        for i, row in enumerate(ROWS):
            w = (444-6*(len(row)-1))/len(row)
            y = 216+34*i
            for j, k in enumerate(row):
                x = 48+j*(w+6)
                label = self.buttons[k]
                self.box(x,y,w,30,WHITE,6)
                start = x+(w-width(label,13.5,"Medium")-23)/2
                self.icon(k,start+8,y+15)
                self.txt(start+23,y+19.6,label,13.5,"Medium",INK,maxw=w-33)
        self.heading(358, t("Что делает каждая кнопка", "What each button does"))
        rows = [
            ("history", t("Открывает список треков для повторной загрузки.", "Shows your tracks so you can download them again."),5),
            ("complaint", t("Открывает поле для сообщения владельцу.", "Opens a reply field for your report to the owner."),None),
            ("sources", t("Показывает, откуда можно скачать аудио.", "Lists the sites and links you can use."),3),
            ("help", t("Показывает инструкцию и текущие лимиты.", "Shows instructions and current limits."),6),
            ("lang", t("Предлагает выбрать русский или английский.", "Lets you choose English or Russian."),None),
            ("about", t("Показывает версию бота и доступные форматы.", "Shows the bot version and supported formats."),None),
        ]
        for i,(k,desc,page) in enumerate(rows):
            y = 374+i*29
            self.rule(y)
            self.icon(k,L+9,y+14.5)
            self.txt(L+26,y+19,self.buttons[k],13,"Bold",INK,maxw=115)
            self.txt(188,y+19,desc,12.8,"Regular",BODY,maxw=R-188)
            if page:
                self.link(L,y,SPAN,29,page)
        self.rule(548)
        self.heading(580,t("Как сменить язык", "How to switch languages"))
        self.box(L,598,207,55,PALE,10)
        self.key(46,608,91,35,"English",fontsize=13)
        self.key(142,608,91,35,"Русский",fontsize=13)
        self.para(259,609,245,t("Нажмите «Язык» и выберите «English» или «Русский». Бот запомнит выбор и обновит меню.",
                                 "Tap Language, then English or Русский. The bot saves your choice and updates the menu."),13.3,18,lines=3)
        self.para(L,674,SPAN,t("Нажмите «Подать жалобу» и ответьте на сообщение бота. Владелец получит текст и ваш Telegram ID. В одной жалобе до 1500 символов. Повторная отправка доступна через минуту.",
                                "Tap “Report an issue” and reply to the bot’s message. The owner receives your text and Telegram ID. Reports can contain up to 1,500 characters. You can send one report per minute."),12.7,16,"Medium",DIM,3)
        self.end()

    def sources(self):
        t = self.t
        self.start(t("Загрузка", "Downloads"))
        self.para(L,125,SPAN,t("Бот работает по ссылке. Поиска по названию нет. Сначала найдите запись на одной из площадок ниже и скопируйте её полный адрес.",
                               "MusicBot needs a link. It cannot search by song title. Find the recording on a supported site first, then copy its full address."),lines=2)
        self.txt(L,181,t("ИСТОЧНИК","SOURCE"),11,"Bold",BLUE)
        self.txt(189,181,t("КАКУЮ ССЫЛКУ СКОПИРОВАТЬ","WHICH LINK TO COPY"),11,"Bold",BLUE)
        info = [
            ("Internet Archive",t("Страница трека или альбома на archive.org либо ссылка на один аудиофайл.",
                                  "A track or album page on archive.org, or a link to an individual audio file.")),
            ("Wikimedia Commons",t("Страница аудиофайла на Викискладе или в Википедии. Статья целиком не подойдёт.",
                                    "An audio file page on Commons or Wikipedia. A link to an article will not work.")),
            ("Jamendo",t("Страница трека или альбома на jamendo.com. Доступны треки, которые автор разрешил скачать.",
                         "A track or album page on jamendo.com. Only tracks the artist allows you to download are available.")),
            (t("Прямая ссылка","Direct link"),t("Ссылка на сам файл. Подойдут MP3, FLAC, OGG, OPUS, M4A, WAV, AAC и другие форматы.",
                                               "The address of the audio file itself. Supported formats include MP3, FLAC, OGG, OPUS, M4A, WAV and AAC.")),
        ]
        for i,(name,body) in enumerate(info):
            y=193+i*60
            self.rule(y)
            self.txt(L,y+24,name,13.1,"Bold",INK,maxw=147)
            self.para(189,y+22,315,body,13.1,17,lines=2)
        self.rule(433)
        self.heading(466,t("От ссылки до файла в чате","From a link to an audio message"))
        self.box(L,485,SPAN,121,PALE,12)
        self.box(163,496,328,35,"#D1F3E2",10)
        example = t("https://audio.example/Veter.flac","https://audio.example/Wind.flac")
        self.txt(327,519,example,13.7,"Medium",TEAL,"center")
        self.box(49,540,280,55,WHITE,10)
        self.disc(78,567,18,BLUE)
        self.path([(73,559),(73,575),(86,567)],WHITE,fill=True)
        self.txt(109,562,t("Ветер","Wind"),15,"Bold",INK)
        self.txt(109,582,"04:05   ·   MP3",12.5,"Medium",DIM)
        self.para(344,557,146,t("Пример адреса. Вставьте свою ссылку.",
                               "Example only. Paste your own link."),12.5,16,"Medium",DIM,3)
        self.para(L,630,SPAN,t("Отправьте адрес с http:// или https://. Если ссылок несколько, бот возьмёт первую. Когда появится «Готово», нажмите на значок воспроизведения.",
                                "Send the link starting with http:// or https://. If you send several links, only the first is used. When you see “Done”, tap the play button."),13.5,18,lines=2)
        self.para(L,678,SPAN,t("Под файлом можно открыть источник. Автор, лицензия и обложка появятся, если эти сведения доступны.",
                                "Open the source from the caption. Artist, licence and artwork are included when available."),13,17,"Medium",DIM,2)
        self.end()

    def album(self):
        t = self.t
        self.start(t("Альбомы", "Albums"))
        self.para(L,125,SPAN,t("Отправьте ссылку на альбом Internet Archive или Jamendo. Если треков несколько, бот покажет список. Единственный трек он пришлёт сразу.",
                               "Send an album link from Internet Archive or Jamendo. If there are several tracks, you’ll see a list. A single track downloads automatically."),lines=2)
        self.box(L,166,SPAN,189,PALE,13)
        self.txt(52,192,t("Пример альбома","Example album"),14.5,"Bold",INK)
        self.txt(R-16,192,t("10 треков","10 tracks"),12.8,"Medium",DIM,"right")
        self.txt(52,215,t("На кнопках могут быть указаны формат и размер исходного файла.",
                          "Buttons can show the original file’s format and size."),13,"Regular",BODY)
        self.key(49,228,442,33,t("9. Рассвет · 3:42 · FLAC 26 МБ","9. Dawn · 3:42 · FLAC 26 MB"),fontsize=13.8)
        self.key(49,268,442,33,t("10. Ветер · 4:05 · FLAC 30 МБ","10. Wind · 4:05 · FLAC 30 MB"),True,13.8)
        self.nav(49,314,442,"2 / 2")
        self.number(49,383,1)
        self.para(73,382,430,t(f"Листайте стрелками. На странице до {PER_PAGE} треков. Для десятого трека откройте вторую страницу.",
                              f"Use the arrows to change pages. Each page holds up to {PER_PAGE} tracks. For track 10, go to the second page."),13.7,18,lines=2)
        self.number(49,434,2)
        self.para(73,433,430,t("Нажмите «10. Ветер». Вы получите один MP3. Когда он придёт, можно выбрать другой трек в том же списке.",
                              "Tap “10. Wind”. You’ll get one MP3. When it arrives, you can pick another track from the same list."),13.7,18,lines=2)
        self.rule(477)
        self.heading(515,t("Как следить за загрузкой", "How to follow progress"))
        self.box(L,536,202,103,PALE,12)
        for y, stage in zip((565,593,621), ("downloading","converting","sending")):
            self.txt(50,y,self.msg["status"][stage],13.5,"Medium",INK,maxw=174)
        self.para(254,550,250,t("Бот обновляет одно сообщение. Некоторые этапы могут пройти быстро. Когда трек придёт в чат, отправьте следующую ссылку.",
                                "The bot updates one message. Some steps may go by quickly. Once the track arrives in the chat, send the next link."),13.7,19,lines=5)
        self.para(L,673,SPAN,t("Если бот показал место в очереди, загрузка начнётся автоматически. Повторно отправлять ссылку не нужно.",
                                "If the bot shows your position in the queue, wait for your turn. There’s no need to send the link again."),13.3,18,"Medium",DIM,2)
        self.end()

    def history(self):
        t = self.t
        self.start(t("История", "History"))
        self.para(L,125,SPAN,t(f"В истории видны только те треки, которые бот отправил вам за последние {DAYS} дней. Самые новые записи находятся вверху.",
                               f"Your history shows only the tracks MusicBot sent you successfully in the last {DAYS} days. The most recent tracks appear first."),lines=2)
        self.box(L,169,SPAN,184,PALE,13)
        self.txt(52,198,t("Пример истории","Example history"),15,"Bold",INK)
        self.txt(R-16,198,t("Дата · Название","Date · Title"),12.5,"Medium",DIM,"right")
        names = [t("22.12 · Рассвет","22.12 · Dawn"),t("21.12 · Ветер","21.12 · Wind"),t("18.12 · Маяк","18.12 · Lighthouse")]
        for i,label in enumerate(names):
            self.key(49,213+i*43,442,36,label,i==1,14)
        steps = [
            t("В левом верхнем углу меню нажмите «История».",
              "Tap History in the top left of the menu."),
            t(f"Найдите трек по дате и названию. Если записей больше {PER_PAGE}, листайте список стрелками внизу.",
              f"Look for the date and track title. If there are more than {PER_PAGE} entries, use the arrows below the list."),
            t("Нажмите «21.12 · Ветер». Бот снова скачает запись из источника и пришлёт новый MP3 в этот чат.",
              "Tap “21.12 · Wind”. MusicBot fetches the recording from the source again and sends a new MP3 to this chat."),
        ]
        for i, (y, text) in enumerate(zip([388,431,485],steps),1):
            self.number(49,y-4,i)
            self.para(73,y,431,text,13.7,18,lines=2)
        self.rule(528)
        self.heading(563,t("Если записи нет в списке", "If a track is missing"))
        self.para(L,591,SPAN,t("Снова нажмите «История», чтобы обновить список. В нём видны только полученные треки. Для старого трека отправьте действующую ссылку ещё раз.",
                            "Reopen History to refresh the list. Only tracks you received appear here. If an entry has expired, send a current link to the track."),13.6,18,lines=3)
        self.box(L,647,SPAN,54,MINT,10)
        self.para(50,669,440,t("Бот не хранит копии аудиофайлов. При повторной загрузке действуют обычные лимиты, а исходная ссылка должна работать.",
                            "The bot keeps no copy of the audio. To download it again, the original link must still work. The usual limits apply."),13.1,17,"Medium",TEAL,2)
        self.end()

    def help(self):
        t = self.t
        self.start(t("Справка", "Help"))
        s = SETTINGS
        self.para(L,125,SPAN,t("Загружайте по одному треку. Чтобы проверить текущие ограничения, нажмите «Справка» во втором ряду меню.",
                               "Download one track at a time. To check the current limits, tap Help in the second row of the menu."),lines=2)
        self.box(L,162,SPAN,88,PALE,12)
        mb = t("МБ","MB")
        minutes = t("мин","min")
        columns = [
            (f"{s['max_source_mb']} {mb}",t("исходный\nфайл", "source\nfile")),
            (f"{s['max_file_bytes']//1_000_000} {mb}",t("итоговый\nMP3", "final\nMP3")),
            (f"{s['max_duration_min']} {minutes}",t("для\nконвертации", "if conversion\nis needed")),
            (str(s['rate_per_min']),t("запросов\nв минуту", "requests\nper minute")),
            (str(s['rate_per_day']),t("запросов\nза 24 часа", "requests\nper 24 hours")),
        ]
        for i,(value,explain) in enumerate(columns):
            x=L+i*SPAN/5
            if i:
                self.path([(x,176),(x,236)],"#BECFEB",1)
            center=x+SPAN/10
            self.txt(center,193,value,17.5,"Bold",BLUE,"center",90)
            for j,part in enumerate(explain.splitlines()):
                self.txt(center,215+j*16,part,12.1,"Medium",INK,"center",90)
        self.para(L,275,SPAN,t("Готовый MP3 бот отправляет без перекодирования. Для него важен размер файла. Ограничение по времени относится к другим форматам.",
                                "An existing MP3 is sent without re-encoding. Its file size still matters. The duration limit applies to audio that needs conversion."),13.45,18,lines=2)
        self.heading(332,t("Если трек не пришёл","If your MP3 hasn’t arrived"))
        items = [
            (t("Ссылка не подошла","Invalid link"),
             t("Скопируйте адрес самого трека или файла. Страница поиска и название песни не подойдут.",
               "Copy the address of the track or audio file. A search page or a song title won’t work.")),
            (t("Источник недоступен","Unsupported source"),
             t("Откройте «Источники». Плейлисты, защищённые записи и треки с запретом скачивания недоступны.",
               "Check Sources. Playlists, protected recordings and tracks with downloads disabled are unavailable.")),
            (t("Превышен лимит\nфайла или времени","File too large or\ntrack too long"),
             t("Выберите файл меньшего размера или более короткий трек. Лимиты указаны в таблице выше.",
               "Choose a smaller file or a shorter track. Check the limits at the top of this page.")),
            (t("Слишком много\nзапросов","Too many requests"),
             t("Подождите указанное время. Затем отправьте ссылку ещё раз.",
               "Wait for the time shown. Then send the link again.")),
            (t("Список устарел","List out of date"),
             t("Снова нажмите «История». Для обновления альбома пришлите ссылку на него ещё раз.",
               "Open History again. To refresh an album list, send the album link again.")),
            (t("Бот перезапустился\nили произошёл сбой","Restart or failure"),
             t("Проверьте чат. Если файла нет и загрузка прервана, отправьте исходную ссылку ещё раз.",
               "Check the chat. If the download stopped and the MP3 hasn’t arrived, send the original link again.")),
            (t("Доступ ограничен","Access restricted"),
             t("Нажмите «Подать жалобу» и уточните причину в ответе на сообщение бота.",
               "Tap “Report an issue” and reply to the prompt to ask why access is restricted.")),
        ]
        for i,(label,desc) in enumerate(items):
            y=349+i*50
            self.rule(y)
            self.para(L,y+20,146,label,13.1,17,"Medium",INK,2)
            self.para(192,y+20,312,desc,13,17,lines=2)
        self.end()

    def build(self):
        self.first()
        self.menu()
        self.sources()
        self.album()
        self.history()
        self.help()
        assert self.n == len(self.titles)
        self.c.save()
        print(self.output)


if __name__ == "__main__":
    register_fonts()
    dest = Path(sys.argv[1]) if len(sys.argv)>1 else OUT
    dest.mkdir(parents=True, exist_ok=True)
    for locale in ("ru","en"):
        Guide(locale,dest).build()

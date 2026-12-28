"""Постоянная панель внизу чата, история загрузок и список треков альбома."""

from __future__ import annotations

from datetime import datetime
from pathlib import PurePosixPath

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup
from yarl import URL

from .i18n import I18n
from .sources.base import TrackOption, is_audio_name
from .storage import Download

#: Ключи раздела [buttons] каталога сообщений, по строкам клавиатуры.
USER_ROWS = (("history", "complaint"), ("sources", "help"), ("lang", "about"))
OWNER_ROWS = (("history", "stats"), *USER_ROWS[1:])
#: Сколько треков показывать на одной странице альбома или истории.
TRACKS_PER_PAGE = 8
#: Наибольшая длина подписи на кнопке трека: длиннее не помещается на экране телефона.
TRACK_LABEL_MAX = 56


def main_keyboard(i18n: I18n, lang: str, *, is_owner: bool = False) -> ReplyKeyboardMarkup:
    """Справа от истории у пользователя подача жалобы, у владельца статистика."""
    rows = OWNER_ROWS if is_owner else USER_ROWS
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=i18n.t(lang, f"buttons.{key}")) for key in row] for row in rows],
        resize_keyboard=True,
        is_persistent=True,
        one_time_keyboard=False,
        input_field_placeholder=i18n.t(lang, "buttons.placeholder"),
    )


def button_texts(i18n: I18n, key: str) -> set[str]:
    """Возвращает подписи кнопки на всех языках.

    После смены языка у пользователя может остаться прежняя клавиатура.
    """
    labels = i18n.variants(f"buttons.{key}")
    # Принимаем и подписи без эмодзи со старых клавиатур.
    return labels | {label.partition(" ")[2] for label in labels if " " in label}


def _track_label(i18n: I18n, lang: str, number: int, option: TrackOption, with_artist: bool) -> str:
    """Собирает подпись кнопки трека: «3. Название · 4:05 · FLAC 30 МБ»; неизвестное пропускает."""
    details = ""
    if option.duration:
        minutes, seconds = divmod(round(option.duration), 60)
        details += f" · {minutes}:{seconds:02d}"
    file = [option.format] if option.format else []
    if option.size:
        megabytes = round(option.size / 1_000_000)
        file.append(i18n.t(lang, "album.size", size=megabytes or "<1"))
    if file:
        details += " · " + " ".join(file)
    # Сокращается только название: длительность, формат и размер должны быть видны всегда.
    prefix = f"{number}. "
    room = TRACK_LABEL_MAX - len(prefix) - len(details)
    name = f"{option.artist} - {option.title}" if with_artist and option.artist else option.title
    name = " ".join(name.split())
    if len(name) > room:
        name = name[: room - 1].rstrip() + "…"
    return prefix + name + details


def _navigation(prefix: str, page: int, pages: int) -> list[InlineKeyboardButton]:
    """Листание по кругу: с последней страницы вперёд — на первую."""
    return [
        InlineKeyboardButton(text="◀️", callback_data=f"{prefix}:{(page - 1) % pages}"),
        InlineKeyboardButton(text=f"{page + 1} / {pages}", callback_data=f"{prefix}:{page}"),
        InlineKeyboardButton(text="▶️", callback_data=f"{prefix}:{(page + 1) % pages}"),
    ]


def history_keyboard(items: list[Download], total: int, max_id: int, page: int) -> InlineKeyboardMarkup:
    """На кнопке — дата и трек, в данных кнопки — только номер задачи."""
    rows = []
    for item in items:
        name = item.title
        if not name:
            # Для записей без тегов показываем имя файла без параметров ссылки.
            url = URL(item.url)
            name = url.name or url.host or str(item.id)
            if is_audio_name(name):
                name = PurePosixPath(name).stem
            name = name.replace("_", " ")
        if item.artist:
            name = f"{item.artist} — {name}"
        date = datetime.fromtimestamp(item.downloaded_at).strftime("%d.%m")
        label = f"{date} · {' '.join(name.split())}"
        if len(label) > TRACK_LABEL_MAX:
            label = label[: TRACK_LABEL_MAX - 1].rstrip() + "…"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"repeat:{item.id}")])
    pages = (total + TRACKS_PER_PAGE - 1) // TRACKS_PER_PAGE
    if pages > 1:
        rows.append(_navigation(f"history:{max_id}", page, pages))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def track_keyboard(
    i18n: I18n, lang: str, menu_id: int, options: list[TrackOption], page: int = 0
) -> InlineKeyboardMarkup:
    """Собирает страницу списка треков: по кнопке на трек и строка листания, если страниц несколько."""
    pages = (len(options) + TRACKS_PER_PAGE - 1) // TRACKS_PER_PAGE
    page = min(max(page, 0), pages - 1)
    # Исполнитель на кнопках нужен только в сборниках, где он у треков разный.
    with_artist = len({o.artist for o in options}) > 1
    start = page * TRACKS_PER_PAGE
    rows = []
    for i in range(start, min(start + TRACKS_PER_PAGE, len(options))):
        label = _track_label(i18n, lang, i + 1, options[i], with_artist)
        rows.append([InlineKeyboardButton(text=label, callback_data=f"pick:{menu_id}:{i}")])
    if pages > 1:
        rows.append(_navigation(f"page:{menu_id}", page, pages))
    return InlineKeyboardMarkup(inline_keyboard=rows)

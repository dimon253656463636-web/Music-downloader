"""Списки треков, из которых пользователи выбирают (SR-UI-05).

Хранятся только в памяти: после перезапуска бота старый список не действует, и ссылку нужно прислать снова.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass

from .sources.base import TrackOption

#: Сколько последних списков помнить; более старые перестают действовать.
MENUS_KEPT = 200


@dataclass(frozen=True)
class TrackMenu:
    """Список треков одного альбома, показанный пользователю."""

    user_id: int
    options: list[TrackOption]


class TrackMenus:
    """Последние показанные списки по номеру задачи, которая их создала."""

    def __init__(self, limit: int = MENUS_KEPT) -> None:
        """Создаёт пустое хранилище на limit списков."""
        self._limit = limit
        self._menus: OrderedDict[int, TrackMenu] = OrderedDict()

    def add(self, menu_id: int, menu: TrackMenu) -> None:
        """Запоминает список, вытесняя самые старые сверх лимита."""
        self._menus[menu_id] = menu
        while len(self._menus) > self._limit:
            self._menus.popitem(last=False)

    def get(self, menu_id: int, user_id: int) -> TrackMenu | None:
        """Возвращает список пользователя; None — список устарел или принадлежит другому."""
        menu = self._menus.get(menu_id)
        return menu if menu is not None and menu.user_id == user_id else None

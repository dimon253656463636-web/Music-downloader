"""Единая ошибка бота с кодом, по которому выбирается текст для пользователя."""

from __future__ import annotations


class BotError(Exception):
    """Ошибка с кодом из раздела 7 SRS; текст для пользователя берётся из каталога сообщений."""

    def __init__(self, code: str, detail: str = "", **params: object) -> None:
        """Запоминает код, подробность для лога (detail) и параметры для текста (params)."""
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.params = params

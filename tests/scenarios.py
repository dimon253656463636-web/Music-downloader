"""Пояснения к вариантам тестов без изменения их идентификаторов и входных данных."""

import re

import pytest


def case(description: str, *values, id: str | None = None):
    """Связывает значения одного варианта с описанием «условие → ожидаемая реакция»."""
    return pytest.param(*values, id=id, marks=pytest.mark.scenario(description))


def describe(item: pytest.Item) -> str:
    """Для обычного теста берёт первую строку документации, для варианта — его пометку."""
    mark = item.get_closest_marker("scenario")
    doc = getattr(getattr(item, "function", None), "__doc__", None) or ""
    template = mark.args[0] if mark else (doc.strip().splitlines() or [item.name])[0]
    params = getattr(getattr(item, "callspec", None), "params", {})

    def substitute(match):
        name = match.group(1)
        value = params.get(name, match.group(0))
        if name == "lang":
            return {"ru": "русский", "en": "английский"}.get(value, str(value))
        if name == "period":
            return {60: "минуту", 86400: "сутки"}.get(value, str(value))
        return str(value)

    return re.sub(r"\{(\w+)\}", substitute, template).strip()

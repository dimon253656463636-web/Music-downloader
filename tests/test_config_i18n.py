"""Настройки бота и тексты на двух языках."""

import pytest

from musicbot.config import ConfigError, load_settings
from musicbot.i18n import I18n, pick_language


def test_env_overrides_toml_and_dotenv(tmp_path):
    """Settings priority: environment > .env > config.toml."""
    config = tmp_path / "config.toml"
    config.write_text('workers = 3\nstreaming_blocklist = ["A.example"]\n', encoding="utf-8")
    dotenv = tmp_path / ".env"
    dotenv.write_text("BOT_TOKEN=from-dotenv\nWORKERS=4\n", encoding="utf-8")
    settings = load_settings(config, dotenv, environ={"WORKERS": "5"})
    assert settings.bot_token == "from-dotenv"
    assert settings.workers == 5
    assert settings.streaming_blocklist == ("a.example",)


def test_secret_in_toml_rejected(tmp_path):
    """Bot token in config.toml is refused (secrets belong in .env)."""
    config = tmp_path / "config.toml"
    config.write_text('bot_token = "123"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(config, tmp_path / ".env", environ={})


def test_token_required(tmp_path):
    """Bot does not start without BOT_TOKEN."""
    with pytest.raises(ConfigError):
        load_settings(tmp_path / "none.toml", tmp_path / ".env", environ={})


def test_project_config_is_valid(tmp_path):
    """The project's real config.toml is valid."""
    from pathlib import Path

    settings = load_settings(Path(__file__).parents[1] / "config.toml", tmp_path / ".env", environ={"BOT_TOKEN": "x"})
    assert settings.max_file_bytes == 50_000_000


def test_catalogs_have_same_keys():
    """Russian and English texts contain the same messages."""
    i18n = I18n()
    catalogs = i18n._catalogs
    assert set(catalogs) == {"ru", "en"}
    assert catalogs["ru"].keys() == catalogs["en"].keys()


def test_all_error_codes_translated():
    """Every error code has a message in both languages."""
    i18n = I18n()
    codes = [
        "E-URL-NONE", "E-URL-INVALID", "E-URL-BLOCKED", "E-SRC-UNSUPPORTED", "E-SRC-PROTECTED", "E-SRC-MULTI", "E-SRC-NO-DOWNLOAD",
        "E-DL-FAIL", "E-SIZE-SOURCE", "E-SIZE-FILE", "E-DUR-LONG", "E-FMT", "E-CV-FAIL", "E-SEND-FAIL", "E-RATE",
        "E-BUSY", "E-QUEUE-FULL", "E-BANNED", "E-RESTART", "E-INTERNAL",
    ]
    for lang in ("ru", "en"):
        for code in codes:
            assert i18n.has(lang, f"errors.{code}"), (lang, code)
    assert i18n.error("ru", "E-RATE", seconds=12).endswith("12 сек.")


def test_buttons_are_distinct_and_fit_limits():
    """Button labels are unique and fit Telegram limits."""
    from musicbot.keyboards import OWNER_ROWS, USER_ROWS

    i18n = I18n()
    keys = [key for row in USER_ROWS + OWNER_ROWS for key in row]
    labels = [i18n.t(lang, f"buttons.{key}") for lang in ("ru", "en") for key in keys]
    # Кнопка узнаётся по тексту на любом языке, поэтому подписи разных кнопок не должны совпадать.
    assert len(set(labels)) == len(labels)
    assert all(not label.startswith("/") for label in labels)
    for lang in ("ru", "en"):
        assert 1 <= len(i18n.t(lang, "buttons.placeholder")) <= 64  # лимит Telegram для подсказки в поле ввода


def test_texts_have_no_unfilled_button_placeholders():
    """Texts point to buttons, not /commands, and have no unfilled placeholders."""
    # Все {btn_...} в текстах должны подставляться подписями кнопок, а команды вида /sources — исчезнуть из текстов.
    i18n = I18n()
    for lang in ("ru", "en"):
        for key in i18n._catalogs[lang]:
            text = i18n.t(lang, key)
            assert "{btn_" not in text, (lang, key)
            if not key.startswith("admin."):
                for command in ("/sources", "/cancel", "/help", "/lang", "/delete_my_data", "/start"):
                    assert command not in text, (lang, key, command)


@pytest.mark.parametrize("lang", ["ru", "en"])
def test_help_contact_only_when_set(lang):
    """Help shows the complaints contact only when it is set."""
    from types import SimpleNamespace

    from musicbot.config import Settings
    from musicbot.handlers.user import help_text

    without = help_text(SimpleNamespace(settings=Settings(bot_token="x"), i18n=I18n()), lang)
    assert "{" not in without
    assert "@owner" not in without and "contact" not in without.lower() and "жалобы" not in without.lower()
    with_contact = help_text(SimpleNamespace(settings=Settings(bot_token="x", owner_contact="@owner"), i18n=I18n()), lang)
    assert with_contact.endswith("@owner")


def test_pick_language():
    """Russian for Russian-speaking users, English for everyone else."""
    assert pick_language("ru") == "ru"
    assert pick_language("ru-RU") == "ru"
    assert pick_language("uk") == "en"
    assert pick_language(None) == "en"

"""Настройки бота и тексты на двух языках."""

import pytest

from musicbot.config import ConfigError, load_settings
from musicbot.i18n import I18n, pick_language

pytestmark = pytest.mark.unit


def test_env_overrides_toml_and_dotenv(tmp_path):
    """Число параллельных задач задано в трёх местах → выбрано 5 из переменных окружения"""
    config = tmp_path / "config.toml"
    config.write_text('workers = 3\nstreaming_blocklist = ["A.example"]\n', encoding="utf-8")
    dotenv = tmp_path / ".env"
    dotenv.write_text("BOT_TOKEN=from-dotenv\nWORKERS=4\n", encoding="utf-8")
    settings = load_settings(config, dotenv, environ={"WORKERS": "5"})
    assert settings.bot_token == "from-dotenv"
    assert settings.workers == 5
    assert settings.streaming_blocklist == ("a.example",)


def test_secret_in_toml_rejected(tmp_path):
    """Токен записан в config.toml → конфигурация отклонена, секрет нужно хранить в окружении или .env"""
    config = tmp_path / "config.toml"
    config.write_text('bot_token = "123"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(config, tmp_path / ".env", environ={})


def test_token_required(tmp_path):
    """Нет BOT_TOKEN → запуск без токена запрещён"""
    with pytest.raises(ConfigError):
        load_settings(tmp_path / "none.toml", tmp_path / ".env", environ={})


def test_project_config_is_valid(tmp_path):
    """Настройки проекта → файл читается, лимит MP3 равен 50 000 000 байт"""
    from pathlib import Path

    settings = load_settings(Path(__file__).parents[1] / "config.toml", tmp_path / ".env", environ={"BOT_TOKEN": "x"})
    assert settings.max_file_bytes == 50_000_000


def test_catalogs_have_same_keys():
    """Русский и английский переводы → совпадают все ключи сообщений"""
    i18n = I18n()
    catalogs = i18n._catalogs
    assert set(catalogs) == {"ru", "en"}
    assert catalogs["ru"].keys() == catalogs["en"].keys()


def test_all_error_codes_translated():
    """Ошибки бота → для каждого кода есть сообщение на обоих языках"""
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
    """Обе раскладки меню → кнопки различимы, подсказка помещается в 64 символа"""
    from musicbot.keyboards import OWNER_ROWS, USER_ROWS

    i18n = I18n()
    keys = {key for row in USER_ROWS + OWNER_ROWS for key in row}
    for layout in (USER_ROWS, OWNER_ROWS):
        row_keys = [key for row in layout for key in row]
        assert len(row_keys) == len(set(row_keys))
    labels = [i18n.t(lang, f"buttons.{key}") for lang in ("ru", "en") for key in keys]
    # Кнопка узнаётся по тексту на любом языке, поэтому подписи разных кнопок не должны совпадать.
    assert len(set(labels)) == len(labels)
    assert all(not label.startswith("/") for label in labels)
    for lang in ("ru", "en"):
        assert 1 <= len(i18n.t(lang, "buttons.placeholder")) <= 64  # лимит Telegram для подсказки в поле ввода


def test_texts_have_no_unfilled_button_placeholders():
    """Тексты с названиями кнопок → подставлены подписи без служебных шаблонов"""
    # Все {btn_...} в текстах должны подставляться подписями кнопок, а команды вида /sources — исчезнуть из текстов.
    i18n = I18n()
    for lang in ("ru", "en"):
        for key in i18n._catalogs[lang]:
            text = i18n.t(lang, key)
            assert "{btn_" not in text, (lang, key)
            if not key.startswith("admin."):
                for command in ("/sources", "/help", "/lang", "/delete_my_data", "/start"):
                    assert command not in text, (lang, key, command)


@pytest.mark.parametrize("lang", ["ru", "en"])
def test_help_contact_only_when_set(lang):
    """Справка, язык {lang} → контакт владельца виден только при заполненной настройке"""
    from types import SimpleNamespace

    from musicbot.config import Settings
    from musicbot.handlers.user import help_text

    without = help_text(SimpleNamespace(settings=Settings(bot_token="x"), i18n=I18n()), lang)
    assert "{" not in without
    assert "@owner" not in without and "contact" not in without.lower() and "жалобы" not in without.lower()
    with_contact = help_text(SimpleNamespace(settings=Settings(bot_token="x", owner_contact="@owner"), i18n=I18n()), lang)
    assert with_contact.endswith("@owner")


def test_pick_language():
    """Выбор языка при первом входе → русский для русскоязычного пользователя, иначе английский"""
    assert pick_language("ru") == "ru"
    assert pick_language("ru-RU") == "ru"
    assert pick_language("uk") == "en"
    assert pick_language(None) == "en"

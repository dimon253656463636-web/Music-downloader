import pytest

from musicbot.config import ConfigError, load_settings
from musicbot.i18n import I18n, pick_language


def test_env_overrides_toml_and_dotenv(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text('workers = 3\nstreaming_blocklist = ["A.example"]\n', encoding="utf-8")
    dotenv = tmp_path / ".env"
    dotenv.write_text("BOT_TOKEN=from-dotenv\nWORKERS=4\n", encoding="utf-8")
    settings = load_settings(config, dotenv, environ={"WORKERS": "5"})
    assert settings.bot_token == "from-dotenv"
    assert settings.workers == 5
    assert settings.streaming_blocklist == ("a.example",)


def test_secret_in_toml_rejected(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text('bot_token = "123"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(config, tmp_path / ".env", environ={})


def test_token_required(tmp_path):
    with pytest.raises(ConfigError):
        load_settings(tmp_path / "none.toml", tmp_path / ".env", environ={})


def test_project_config_is_valid(tmp_path):
    from pathlib import Path

    settings = load_settings(Path(__file__).parents[1] / "config.toml", tmp_path / ".env", environ={"BOT_TOKEN": "x"})
    assert settings.max_file_bytes == 50_000_000


def test_catalogs_have_same_keys():
    i18n = I18n()
    catalogs = i18n._catalogs
    assert set(catalogs) == {"ru", "en"}
    assert catalogs["ru"].keys() == catalogs["en"].keys()


def test_all_error_codes_translated():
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


def test_pick_language():
    assert pick_language("ru") == "ru"
    assert pick_language("ru-RU") == "ru"
    assert pick_language("uk") == "en"
    assert pick_language(None) == "en"

# Telegram-бот: аудио из открытых источников

Бот принимает ссылку на трек из открытого источника (Internet Archive или прямая ссылка на аудиофайл), скачивает его, при необходимости конвертирует в MP3 и присылает в чат. Требования — в [StRS.md](StRS.md) и [SRS.md](SRS.md).

## Установка (Windows)

Нужны Python 3.10+ и FFmpeg (`ffmpeg` и `ffprobe` в PATH или пути в `config.toml`).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
copy .env.example .env
```

В `.env` впишите `BOT_TOKEN` (от @BotFather) и `OWNER_ID` (ваш Telegram ID). В `config.toml` заполните `owner_contact` — он показывается в /help как контакт для жалоб.

## Запуск

```powershell
.\.venv\Scripts\python.exe -m musicbot
```

Данные (база SQLite, логи, временные файлы) лежат в `data/`. Остановка — Ctrl+C: незавершённые задачи будут прерваны, а пользователи получат уведомление при следующем запуске.

## Тесты

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Тесты конвертации и конвейера используют локальный FFmpeg и пропускаются, если его нет.

## Команды

Пользователь: /start, /help, /sources, /cancel, /lang, /delete_my_data.
Владелец (OWNER_ID): /stats, /ban ID [часы], /unban ID, /ban_domain домен, /unban_domain домен.

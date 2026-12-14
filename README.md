# Telegram-бот: аудио из открытых источников

Бот принимает ссылку на трек из открытого источника (Internet Archive, Wikimedia Commons, Jamendo или прямая ссылка на аудиофайл), скачивает его, при необходимости конвертирует в MP3 и присылает в чат. По ссылке на альбом Internet Archive или Jamendo предлагает выбрать трек из списка. Требования — в [StRS.md](StRS.md) и [SRS.md](SRS.md).

## Установка (Windows)

Нужны Python 3.10+ и FFmpeg (`ffmpeg` и `ffprobe` в PATH или пути в `config.toml`).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
copy .env.example .env
```

В `.env` впишите `BOT_TOKEN` (от @BotFather) и `OWNER_ID` (ваш Telegram ID). Для источника Jamendo нужен бесплатный ключ: зарегистрируйтесь на https://devportal.jamendo.com, создайте приложение и впишите его Client ID в `.env` как `JAMENDO_CLIENT_ID=…`; без ключа Jamendo просто не подключается. В `config.toml` заполните `owner_contact` — он показывается в /help как контакт для жалоб.

## Запуск

```powershell
.\.venv\Scripts\python.exe -m musicbot
```

Данные (база SQLite, логи, временные файлы) лежат в `data/`. Остановка — Ctrl+C: незавершённые задачи будут прерваны, а пользователи получат уведомление при следующем запуске. Одновременно может работать только один экземпляр бота (блокировка `data/bot.lock`). После сбоя или при недоступной сети бот сам перезапускается с паузой от 5 секунд до 5 минут.

## Автозапуск при входе в Windows

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1
```

Скрипт создаёт задачу Планировщика `MusicBot`: бот стартует без окна (`pythonw.exe`) при каждом входе пользователя в систему, работает и от батареи, без ограничения по времени. Логи — в `data/logs/bot.log`, ошибки до запуска (например, в конфигурации) — в `data/logs/startup.log`.

```powershell
Start-ScheduledTask -TaskName MusicBot   # запустить сейчас
Stop-ScheduledTask -TaskName MusicBot    # остановить (перед ручным запуском из консоли)
powershell -ExecutionPolicy Bypass -File scripts\uninstall_autostart.ps1   # удалить автозапуск
```

## Тесты

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Тесты конвертации и конвейера используют локальный FFmpeg и пропускаются, если его нет.

## Команды

Пользователь управляет ботом кнопками внизу чата: «Источники», «Справка», «Отменить задачу», «Язык», «О боте» (у владельца ещё «Статистика»).
Владелец (OWNER_ID): /stats, /ban ID [часы], /unban ID, /ban_domain домен, /unban_domain домен.

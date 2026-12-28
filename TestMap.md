# Карта тестов MusicBot

**28 декабря 2026 года прошли все 360 проверок** — 252 модульных и 108 интеграционных.

Слева указаны функции бота и файлы с их кодом. Справа — названия проверок и файлы тестов. Нажмите на название проверки, чтобы перейти к сценариям из этого файла. Ссылка с расширением `.py` открывает исходный код.

<a id="contents"></a>

## Разделы

1. [Запуск и настройки](#startup)
2. [Интерфейс и доступ](#interface)
3. [Загрузка и хранение](#downloads)
4. [Сеть и сбои](#connection)
5. [Источники](#sources)
6. [Потеря интернета и восстановление связи](#offline)
7. [Все сценарии и ожидаемые результаты](#scenarios)

Один тест может проверять несколько файлов. В общем итоге каждый вариант входных данных учитывается один раз. Сопутствующие вызовы функций в основную таблицу не входят.

<a id="startup"></a>

## Запуск и настройки

| Что тестируется и где находится код | Проверки и файлы тестов |
| --- | --- |
| **Запуск, подключение обработчиков и восстановление после сбоя**<br>[`musicbot/app.py`](musicbot/app.py) | [Одно уведомление после прерывания загрузки](#cases-test-acceptance) — [`test_acceptance.py`](tests/test_acceptance.py)<br>[Запуск без интернета и восстановление работы после сбоя](#cases-test-instance) — [`test_instance.py`](tests/test_instance.py)<br>[Очистка старого меню Telegram](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py)<br>[Запуск, ведение журнала и освобождение ресурсов](#cases-test-unit-lifecycle) — [`test_unit_lifecycle.py`](tests/test_unit_lifecycle.py) |
| **Точка входа, перезапуск и коды завершения**<br>[`musicbot/__main__.py`](musicbot/__main__.py) | [Паузы между попытками запуска и отказ при неверном токене](#cases-test-instance) — [`test_instance.py`](tests/test_instance.py)<br>[Коды выхода и снятие блокировки при завершении](#cases-test-unit-lifecycle) — [`test_unit_lifecycle.py`](tests/test_unit_lifecycle.py) |
| **Защита от одновременного запуска двух копий**<br>[`musicbot/instance.py`](musicbot/instance.py) | [Запрет второго запуска до закрытия первой копии](#cases-test-instance) — [`test_instance.py`](tests/test_instance.py)<br>[Отказ без ожидания и повторное снятие блокировки](#cases-test-unit-boundaries) — [`test_unit_boundaries.py`](tests/test_unit_boundaries.py) |
| **Чтение и проверка настроек**<br>[`musicbot/config.py`](musicbot/config.py) | [Приоритет настроек и проверка токена](#cases-test-config-i18n) — [`test_config_i18n.py`](tests/test_config_i18n.py)<br>[Ошибки синтаксиса и недопустимые значения настроек](#cases-test-unit-media) — [`test_unit_media.py`](tests/test_unit_media.py) |
| **Версия бота в разделе «О боте»**<br>[`musicbot/__init__.py`](musicbot/__init__.py) | [Совпадение версии в сообщении бота и в коде](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py) |
| **Подключение компонентов бота при запуске**<br>[`musicbot/context.py`](musicbot/context.py) | _Косвенно при сборке бота. Отдельного теста AppContext нет._<br>[Подготовка окружения для проверки загрузок и блокировок](#cases-test-acceptance) — [`test_acceptance.py`](tests/test_acceptance.py)<br>[Сборка бота после восстановления связи](#cases-test-instance) — [`test_instance.py`](tests/test_instance.py)<br>[Подключение базы и обработчиков к тестовому чату](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py)<br>[Подготовка компонентов бота при запуске](#cases-test-unit-lifecycle) — [`test_unit_lifecycle.py`](tests/test_unit_lifecycle.py) |

[К разделам](#contents)

<a id="interface"></a>

## Интерфейс и доступ

| Что тестируется и где находится код | Проверки и файлы тестов |
| --- | --- |
| **Диалог, история, выбор трека и отправка жалоб**<br>[`musicbot/handlers/user.py`](musicbot/handlers/user.py) | [Вторая ссылка во время загрузки и повтор из истории](#cases-test-acceptance) — [`test_acceptance.py`](tests/test_acceptance.py)<br>[Контакт владельца в справке на двух языках](#cases-test-config-i18n) — [`test_config_i18n.py`](tests/test_config_i18n.py)<br>[Первый вход, меню, история, выбор трека и отправка жалобы](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py)<br>[Ошибки ввода, проверка жалобы и сбой связи при её отправке](#cases-test-unit-handlers) — [`test_unit_handlers.py`](tests/test_unit_handlers.py) |
| **Права владельца, статистика и блокировки**<br>[`musicbot/handlers/admin.py`](musicbot/handlers/admin.py) | [Блокировка пользователя или домена при ожидании в очереди](#cases-test-acceptance) — [`test_acceptance.py`](tests/test_acceptance.py)<br>[Доступ к статистике и отображение данных за семь дней](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py)<br>[Срок блокировки, неверный ввод и расчёт доли успеха](#cases-test-unit-handlers) — [`test_unit_handlers.py`](tests/test_unit_handlers.py) |
| **Доступ к чату и распознавание ответа на запрос жалобы**<br>[`musicbot/handlers/middleware.py`](musicbot/handlers/middleware.py) | [Доступ к справке и жалобам при блокировке](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py)<br>[Фильтрация групповых сообщений и распознавание жалоб](#cases-test-unit-handlers) — [`test_unit_handlers.py`](tests/test_unit_handlers.py) |
| **Кнопки, раскладки меню и навигация**<br>[`musicbot/keyboards.py`](musicbot/keyboards.py) | [Расположение шести кнопок у пользователя и владельца](#cases-test-alerts-icons) — [`test_alerts_icons.py`](tests/test_alerts_icons.py)<br>[Уникальность подписей и длина подсказки до 64 символов](#cases-test-config-i18n) — [`test_config_i18n.py`](tests/test_config_i18n.py)<br>[Отправка трека, выбранного кнопкой в альбоме](#cases-test-jobs) — [`test_jobs.py`](tests/test_jobs.py)<br>[Доступность меню, смена языка и переходы между страницами](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py)<br>[Действия кнопок и подписи записей в истории](#cases-test-unit-handlers) — [`test_unit_handlers.py`](tests/test_unit_handlers.py) |
| **Выбор трека и доступ к спискам альбомов**<br>[`musicbot/menus.py`](musicbot/menus.py) | [Соответствие отправленного трека выбору пользователя](#cases-test-jobs) — [`test_jobs.py`](tests/test_jobs.py)<br>[Листание альбома, удаление старых списков и запрет чужих](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py)<br>[Доступность списка треков после сбоя базы данных](#cases-test-unit-queue) — [`test_unit_queue.py`](tests/test_unit_queue.py) |
| **Выбор языка, переводы и подстановка текста**<br>[`musicbot/i18n.py`](musicbot/i18n.py) | [Полнота переводов, тексты ошибок и выбор языка](#cases-test-config-i18n) — [`test_config_i18n.py`](tests/test_config_i18n.py)<br>[Русские и английские подписи кнопок и сообщений](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py)<br>[Остановка запуска при отсутствии основного перевода](#cases-test-unit-boundaries) — [`test_unit_boundaries.py`](tests/test_unit_boundaries.py)<br>[Распознавание кнопок и обработка неизвестного языка](#cases-test-unit-handlers) — [`test_unit_handlers.py`](tests/test_unit_handlers.py) |
| **Пакет обработчиков**<br>[`musicbot/handlers/__init__.py`](musicbot/handlers/__init__.py) | _Только описание пакета. Отдельных проверок нет._ |

[К разделам](#contents)

<a id="downloads"></a>

## Загрузка и хранение

| Что тестируется и где находится код | Проверки и файлы тестов |
| --- | --- |
| **Очередь, параллельные задачи и доставка результата**<br>[`musicbot/jobs.py`](musicbot/jobs.py) | [Лимиты длительности и размера, повторная загрузка](#cases-test-acceptance) — [`test_acceptance.py`](tests/test_acceptance.py)<br>[Параллельные загрузки, заполненная очередь и выдача MP3](#cases-test-jobs) — [`test_jobs.py`](tests/test_jobs.py)<br>[Выбор трека, повтор из истории и меню во время загрузки](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py)<br>[Переполнение очереди, сбои обработки и очистка файлов](#cases-test-unit-queue) — [`test_unit_queue.py`](tests/test_unit_queue.py) |
| **Проверка аудио, преобразование, теги и обложки**<br>[`musicbot/media.py`](musicbot/media.py) | [Совпадение MP3 и тегов при повторной обработке FLAC](#cases-test-acceptance) — [`test_acceptance.py`](tests/test_acceptance.py)<br>[Преобразование WAV, запись тегов и загрузка обложки](#cases-test-jobs) — [`test_jobs.py`](tests/test_jobs.py)<br>[Форматы аудио, качество звука и безопасные имена файлов](#cases-test-media) — [`test_media.py`](tests/test_media.py)<br>[Сбои FFmpeg, сохранение битрейта и лимит размера обложки](#cases-test-unit-media) — [`test_unit_media.py`](tests/test_unit_media.py) |
| **Ограничения частоты запросов и время ожидания**<br>[`musicbot/ratelimit.py`](musicbot/ratelimit.py) | [Повтор запроса до, в момент и после истечения паузы](#cases-test-acceptance) — [`test_acceptance.py`](tests/test_acceptance.py)<br>[Квоты за минуту и сутки, блокировка за нарушения](#cases-test-storage-limits) — [`test_storage_limits.py`](tests/test_storage_limits.py)<br>[Округление времени ожидания и учёт запросов без дублей](#cases-test-unit-storage) — [`test_unit_storage.py`](tests/test_unit_storage.py) |
| **SQLite, история загрузок, блокировки и статистика**<br>[`musicbot/storage.py`](musicbot/storage.py) | [Срок хранения истории и восстановление после перезапуска](#cases-test-acceptance) — [`test_acceptance.py`](tests/test_acceptance.py)<br>[Запись результата загрузки и применение блокировок](#cases-test-jobs) — [`test_jobs.py`](tests/test_jobs.py)<br>[Обновление базы, очистка старых записей и статистика](#cases-test-storage-limits) — [`test_storage_limits.py`](tests/test_storage_limits.py)<br>[Сохранение языка, доступ к истории и лимит обращений](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py)<br>[Изменение структуры базы, сроки запретов и подсчёт запросов](#cases-test-unit-storage) — [`test_unit_storage.py`](tests/test_unit_storage.py) |

[К разделам](#contents)

<a id="connection"></a>

## Сеть и сбои

| Что тестируется и где находится код | Проверки и файлы тестов |
| --- | --- |
| **Сетевые запросы, перенаправления и лимит размера файла**<br>[`musicbot/net.py`](musicbot/net.py) | [Получение WAV по сети для преобразования в MP3](#cases-test-jobs) — [`test_jobs.py`](tests/test_jobs.py)<br>[Перенаправления, размеры файлов и ответы сервера](#cases-test-net) — [`test_net.py`](tests/test_net.py)<br>[Проверка DNS, размера потока и повтора после тайм-аута](#cases-test-unit-transport) — [`test_unit_transport.py`](tests/test_unit_transport.py) |
| **Проверка ссылок, доменов и IP-адресов**<br>[`musicbot/urlcheck.py`](musicbot/urlcheck.py) | [Длина ссылки в 2047, 2048 и 2049 символов](#cases-test-acceptance) — [`test_acceptance.py`](tests/test_acceptance.py)<br>[Запрет переходов на внутренние адреса и запрещённые домены](#cases-test-net) — [`test_net.py`](tests/test_net.py)<br>[Объяснение причины отказа в чате](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py)<br>[Ошибки в адресе, номере порта и записи IPv6](#cases-test-unit-boundaries) — [`test_unit_boundaries.py`](tests/test_unit_boundaries.py)<br>[Запрет соединения при наличии локального адреса в DNS](#cases-test-unit-transport) — [`test_unit_transport.py`](tests/test_unit_transport.py)<br>[Извлечение ссылок, проверка адресов и выбор источника](#cases-test-urlcheck) — [`test_urlcheck.py`](tests/test_urlcheck.py) |
| **Повторные запросы к Telegram и обновление статуса**<br>[`musicbot/tg.py`](musicbot/tg.py) | [Паузы при ограничениях Telegram и потере сети](#cases-test-acceptance) — [`test_acceptance.py`](tests/test_acceptance.py)<br>[Обновление статуса при конвертации и отправке MP3](#cases-test-jobs) — [`test_jobs.py`](tests/test_jobs.py)<br>[Уведомление следующего пользователя после ошибки отправки](#cases-test-unit-lifecycle) — [`test_unit_lifecycle.py`](tests/test_unit_lifecycle.py)<br>[Предел числа повторов и объединение обновлений статуса](#cases-test-unit-transport) — [`test_unit_transport.py`](tests/test_unit_transport.py) |
| **Уведомления владельцу о сбоях и восстановлении связи**<br>[`musicbot/alerts.py`](musicbot/alerts.py) | [Уведомления о потере связи, сбое бота и недоступности базы](#cases-test-alerts-icons) — [`test_alerts_icons.py`](tests/test_alerts_icons.py)<br>[Порог оповещения при обрыве связи на 299, 300 и 301 секунду](#cases-test-unit-lifecycle) — [`test_unit_lifecycle.py`](tests/test_unit_lifecycle.py) |
| **Коды ошибок и параметры сообщений**<br>[`musicbot/errors.py`](musicbot/errors.py) | [Превышение длины ссылки и частоты запросов](#cases-test-acceptance) — [`test_acceptance.py`](tests/test_acceptance.py)<br>[Коллекция, отсутствующая запись или файл без аудио](#cases-test-archive-org) — [`test_archive_org.py`](tests/test_archive_org.py)<br>[Запрет загрузки, ошибка сервиса или отсутствие трека](#cases-test-jamendo) — [`test_jamendo.py`](tests/test_jamendo.py)<br>[Повторная заявка и заполненная очередь](#cases-test-jobs) — [`test_jobs.py`](tests/test_jobs.py)<br>[Отсутствие аудиодорожки в файле](#cases-test-media) — [`test_media.py`](tests/test_media.py)<br>[Превышение размера, ошибки сети и запрещённые адреса](#cases-test-net) — [`test_net.py`](tests/test_net.py)<br>[Ограничение запросов за минуту и время ожидания](#cases-test-storage-limits) — [`test_storage_limits.py`](tests/test_storage_limits.py)<br>[Неверный адрес или некорректный ответ источника](#cases-test-unit-boundaries) — [`test_unit_boundaries.py`](tests/test_unit_boundaries.py)<br>[Ошибки анализа аудио и преобразования файла](#cases-test-unit-media) — [`test_unit_media.py`](tests/test_unit_media.py)<br>[Превышение лимита очереди](#cases-test-unit-queue) — [`test_unit_queue.py`](tests/test_unit_queue.py)<br>[Округление оставшегося времени до следующей попытки](#cases-test-unit-storage) — [`test_unit_storage.py`](tests/test_unit_storage.py)<br>[Превышение размера или получение страницы вместо аудио](#cases-test-unit-transport) — [`test_unit_transport.py`](tests/test_unit_transport.py)<br>[Некорректные ссылки, запрет домена и неизвестный источник](#cases-test-urlcheck) — [`test_urlcheck.py`](tests/test_urlcheck.py)<br>[Отсутствующий файл или видео вместо аудио](#cases-test-wikimedia) — [`test_wikimedia.py`](tests/test_wikimedia.py) |

[К разделам](#contents)

<a id="sources"></a>

## Источники

| Что тестируется и где находится код | Проверки и файлы тестов |
| --- | --- |
| **Регистрация источников и выбор обработчика ссылки**<br>[`musicbot/sources/registry.py`](musicbot/sources/registry.py) | [Отключение Jamendo при отсутствии ключа](#cases-test-jamendo) — [`test_jamendo.py`](tests/test_jamendo.py)<br>[Отображение только доступных источников в меню](#cases-test-ui) — [`test_ui.py`](tests/test_ui.py)<br>[Подключение активных обработчиков и выбор по ссылке](#cases-test-unit-media) — [`test_unit_media.py`](tests/test_unit_media.py)<br>[Выбор источника и отказ для неподдерживаемого сайта](#cases-test-urlcheck) — [`test_urlcheck.py`](tests/test_urlcheck.py) |
| **Данные трека, название, исполнитель, лицензия и выбор из альбома**<br>[`musicbot/sources/base.py`](musicbot/sources/base.py) | [Авторы, лицензии и названия треков в альбоме](#cases-test-archive-org) — [`test_archive_org.py`](tests/test_archive_org.py)<br>[Данные записи и список треков, доступных для загрузки](#cases-test-jamendo) — [`test_jamendo.py`](tests/test_jamendo.py)<br>[Определение исполнителя и названия по имени файла](#cases-test-unit-media) — [`test_unit_media.py`](tests/test_unit_media.py)<br>[Удаление повторного имени исполнителя из названия](#cases-test-urlcheck) — [`test_urlcheck.py`](tests/test_urlcheck.py)<br>[Получение ссылки, названия, автора и лицензии](#cases-test-wikimedia) — [`test_wikimedia.py`](tests/test_wikimedia.py) |
| **Прямые ссылки и распознавание формата по имени файла**<br>[`musicbot/sources/direct.py`](musicbot/sources/direct.py) | [Загрузка FLAC по ссылке и повтор из истории](#cases-test-acceptance) — [`test_acceptance.py`](tests/test_acceptance.py)<br>[Получение WAV с указанием исполнителя и названия](#cases-test-jobs) — [`test_jobs.py`](tests/test_jobs.py)<br>[Распознавание прямой ссылки и разбор имени файла](#cases-test-unit-media) — [`test_unit_media.py`](tests/test_unit_media.py)<br>[Распознавание аудиоформатов по расширению](#cases-test-urlcheck) — [`test_urlcheck.py`](tests/test_urlcheck.py) |
| **Internet Archive, выбор файлов и порядок треков в альбоме**<br>[`musicbot/sources/archive_org.py`](musicbot/sources/archive_org.py) | [Распознавание альбома, порядок треков и выбор MP3](#cases-test-archive-org) — [`test_archive_org.py`](tests/test_archive_org.py)<br>[Распознавание страниц и прямых ссылок Internet Archive](#cases-test-urlcheck) — [`test_urlcheck.py`](tests/test_urlcheck.py) |
| **Jamendo, разрешение на загрузку и ответы API**<br>[`musicbot/sources/jamendo.py`](musicbot/sources/jamendo.py) | [Разрешения на загрузку, выбор трека и повтор пустого ответа](#cases-test-jamendo) — [`test_jamendo.py`](tests/test_jamendo.py)<br>[Отказ при чужой ссылке или неверной структуре ответа](#cases-test-unit-boundaries) — [`test_unit_boundaries.py`](tests/test_unit_boundaries.py) |
| **Wikimedia Commons, форматы и метаданные файлов**<br>[`musicbot/sources/wikimedia.py`](musicbot/sources/wikimedia.py) | [Отсев посторонних страниц и очистка разметки в описании](#cases-test-unit-boundaries) — [`test_unit_boundaries.py`](tests/test_unit_boundaries.py)<br>[Чтение данных файла, отказ для видео и отсутствующих файлов](#cases-test-wikimedia) — [`test_wikimedia.py`](tests/test_wikimedia.py) |
| **Пакет источников**<br>[`musicbot/sources/__init__.py`](musicbot/sources/__init__.py) | _Только описание пакета. Отдельных проверок нет._ |

[К разделам](#contents)

<a id="offline"></a>

## Потеря интернета и восстановление связи

**Все 10 сценариев прошли повторную проверку.** Они входят в общий результат. Тесты имитируют ошибки сети и ход времени. Реальное отключение интернета во время передачи аудиофайла не проверялось.

| Ситуация и файл бота | Ожидаемый результат и тест |
| --- | --- |
| **Нет интернета при запуске бота**<br>[`musicbot/app.py`](musicbot/app.py)<br>[`musicbot/__main__.py`](musicbot/__main__.py) | После восстановления связи бот возобновляет работу<br>[`test_instance.py`](tests/test_instance.py#L45) |
| **Два сбоя запуска подряд**<br>[`musicbot/__main__.py`](musicbot/__main__.py) | Перезапуск через 5 и 15 с, после штатной остановки повторов нет<br>[`test_instance.py`](tests/test_instance.py#L24) |
| **Связь вернулась через 299 с, порог 300 с**<br>[`musicbot/alerts.py`](musicbot/alerts.py) | Оповещения нет<br>[`test_unit_lifecycle.py`](tests/test_unit_lifecycle.py#L187) |
| **Связь вернулась ровно через 300 с**<br>[`musicbot/alerts.py`](musicbot/alerts.py) | Подготовлено одно оповещение<br>[`test_unit_lifecycle.py`](tests/test_unit_lifecycle.py#L187) |
| **Связь вернулась через 301 с, порог превышен**<br>[`musicbot/alerts.py`](musicbot/alerts.py) | Подготовлено одно оповещение<br>[`test_unit_lifecycle.py`](tests/test_unit_lifecycle.py#L187) |
| **Доставка оповещения после обрыва на 301 секунду**<br>[`musicbot/alerts.py`](musicbot/alerts.py) | После восстановления владелец получает одно уведомление с длительностью сбоя<br>[`test_alerts_icons.py`](tests/test_alerts_icons.py#L18) |
| **Обрыв на 299 секунд и аварийный перезапуск**<br>[`musicbot/alerts.py`](musicbot/alerts.py) | Оповещение только о перезапуске, без повторов<br>[`test_alerts_icons.py`](tests/test_alerts_icons.py#L53) |
| **Telegram запросил паузу на 7 секунд, затем связь пропала**<br>[`musicbot/tg.py`](musicbot/tg.py) | Ожидание 7, 1, 2 и 4 с, затем остановка повторов<br>[`test_acceptance.py`](tests/test_acceptance.py#L259) |
| **Источник не ответил вовремя**<br>[`musicbot/net.py`](musicbot/net.py) | Повтор успешно вернул данные<br>[`test_unit_transport.py`](tests/test_unit_transport.py#L145) |
| **Сбой связи с Telegram при отправке жалобы**<br>[`musicbot/handlers/user.py`](musicbot/handlers/user.py) | Пользователь видит причину недоставки и может повторить<br>[`test_unit_handlers.py`](tests/test_unit_handlers.py#L417) |

[К разделам](#contents)

<a id="scenarios"></a>

## Все сценарии и ожидаемые результаты

Раскройте нужную группу. У каждого сценария указаны тип теста и ссылка на проверяющую функцию. Строки с одинаковым именем функции отличаются входными данными.

<a id="cases-test-acceptance"></a>

### Приёмка и граничные значения

[`tests/test_acceptance.py`](tests/test_acceptance.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (25)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Ссылка из 2047 символов, на один меньше лимита**<br>Модульный тест | Длина допустима<br>[`test_url_length`](tests/test_acceptance.py#L42) |
| **Ссылка из 2048 символов, ровно лимит**<br>Модульный тест | Длина допустима<br>[`test_url_length`](tests/test_acceptance.py#L42) |
| **Ссылка из 2049 символов, на один больше лимита**<br>Модульный тест | Отказ из-за длины (E-URL-INVALID)<br>[`test_url_length`](tests/test_acceptance.py#L42) |
| **Квота 5 за минуту, до конца паузы 1 с**<br>Интеграционный тест | Отказ с ожиданием 1 с (E-RATE)<br>[`test_promised_wait`](tests/test_acceptance.py#L64) |
| **Квота 50 за сутки, до конца паузы 1 с**<br>Интеграционный тест | Отказ с ожиданием 1 с (E-RATE)<br>[`test_promised_wait`](tests/test_acceptance.py#L64) |
| **Квота 5 за минуту, повтор ровно в конце паузы**<br>Интеграционный тест | Запрос принят<br>[`test_promised_wait`](tests/test_acceptance.py#L64) |
| **Квота 50 за сутки, повтор ровно в конце паузы**<br>Интеграционный тест | Запрос принят<br>[`test_promised_wait`](tests/test_acceptance.py#L64) |
| **Квота 5 за минуту, повтор через 1 с после паузы**<br>Интеграционный тест | Запрос принят<br>[`test_promised_wait`](tests/test_acceptance.py#L64) |
| **Квота 50 за сутки, повтор через 1 с после паузы**<br>Интеграционный тест | Запрос принят<br>[`test_promised_wait`](tests/test_acceptance.py#L64) |
| **До истечения 30 суток осталась 1 с**<br>Интеграционный тест | Запись видна и доступна для повтора<br>[`test_history_ttl`](tests/test_acceptance.py#L98) |
| **Записи ровно 30 суток**<br>Интеграционный тест | Запись ещё видна и доступна для повтора<br>[`test_history_ttl`](tests/test_acceptance.py#L98) |
| **Записи 30 суток и 1 с**<br>Интеграционный тест | Запись скрыта, повтор недоступен<br>[`test_history_ttl`](tests/test_acceptance.py#L98) |
| **FLAC длится 33 мин 59 с, лимит 34 мин**<br>Интеграционный тест | Конвертация разрешена, MP3 отправлен<br>[`test_pipeline_limits`](tests/test_acceptance.py#L133) |
| **FLAC длится ровно 34 мин**<br>Интеграционный тест | Конвертация разрешена, MP3 отправлен<br>[`test_pipeline_limits`](tests/test_acceptance.py#L133) |
| **FLAC длится 34 мин 1 с**<br>Интеграционный тест | Отказ до конвертации (E-DUR-LONG), файл не отправлен<br>[`test_pipeline_limits`](tests/test_acceptance.py#L133) |
| **MP3 размером 49 999 999 байт, на байт меньше лимита**<br>Интеграционный тест | Файл отправлен<br>[`test_pipeline_limits`](tests/test_acceptance.py#L133) |
| **MP3 размером ровно 50 000 000 байт**<br>Интеграционный тест | Файл отправлен<br>[`test_pipeline_limits`](tests/test_acceptance.py#L133) |
| **MP3 размером 50 000 001 байт**<br>Интеграционный тест | Отказ по размеру (E-SIZE-FILE), файл не отправлен<br>[`test_pipeline_limits`](tests/test_acceptance.py#L133) |
| **Блокировка пользователя в очереди**<br>Интеграционный тест | Задание прервано, снятие запрета возвращает доступ<br>[`test_admin_commands_and_queue`](tests/test_acceptance.py#L168) |
| **Блокировка домена в очереди**<br>Интеграционный тест | Задание прервано, снятие запрета возвращает доступ<br>[`test_admin_commands_and_queue`](tests/test_acceptance.py#L168) |
| **Вторая ссылка во время загрузки, язык русский**<br>Интеграционный тест | Бот просит подождать, отправляет и сохраняет только первый трек<br>[`test_second_link_during_download`](tests/test_acceptance.py#L196) |
| **Вторая ссылка во время загрузки, язык английский**<br>Интеграционный тест | Бот просит подождать, отправляет и сохраняет только первый трек<br>[`test_second_link_during_download`](tests/test_acceptance.py#L196) |
| **Два перезапуска после прерывания**<br>Интеграционный тест | Только автор прерванного задания получает одно уведомление<br>[`test_restart_notice_once`](tests/test_acceptance.py#L242) |
| **Telegram просит паузу 7 с, затем пропадает сеть**<br>Модульный тест | Ожидание 7, 1, 2 и 4 с, затем остановка повторов<br>[`test_telegram_backoff`](tests/test_acceptance.py#L259) |
| **Ссылка на FLAC и повтор из истории**<br>Интеграционный тест | Два одинаковых MP3 с верными тегами, временные файлы удалены<br>[`test_flac_delivery_and_repeat`](tests/test_acceptance.py#L277) |

</details>

<a id="cases-test-alerts-icons"></a>

### Уведомления и кнопки меню

[`tests/test_alerts_icons.py`](tests/test_alerts_icons.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (7)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Связи нет 301 с**<br>Интеграционный тест | После восстановления владелец получает одно уведомление с длительностью сбоя<br>[`test_long_network_outage_alert_once_after_recovery`](tests/test_alerts_icons.py#L18) |
| **Обрыв связи на 299 с и аварийный перезапуск**<br>Модульный тест | Оповещение только о перезапуске, без повторов<br>[`test_short_disconnect_is_silent_and_crash_is_reported`](tests/test_alerts_icons.py#L53) |
| **Меню пользователя, язык русский**<br>Модульный тест | 3 ряда по 2 кнопки, жалоба рядом с историей<br>[`test_standard_menu_emoji`](tests/test_alerts_icons.py#L84) |
| **Меню пользователя, язык английский**<br>Модульный тест | 3 ряда по 2 кнопки, жалоба рядом с историей<br>[`test_standard_menu_emoji`](tests/test_alerts_icons.py#L84) |
| **Меню владельца, язык русский**<br>Модульный тест | 3 ряда по 2 кнопки, статистика рядом с историей<br>[`test_standard_menu_emoji`](tests/test_alerts_icons.py#L84) |
| **Меню владельца, язык английский**<br>Модульный тест | 3 ряда по 2 кнопки, статистика рядом с историей<br>[`test_standard_menu_emoji`](tests/test_alerts_icons.py#L84) |
| **База недоступна**<br>Модульный тест | Владелец получает одно уведомление без внутренних деталей<br>[`test_storage_error_alert_works_even_if_database_cannot_be_read`](tests/test_alerts_icons.py#L95) |

</details>

<a id="cases-test-archive-org"></a>

### Internet Archive

[`tests/test_archive_org.py`](tests/test_archive_org.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (15)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Ссылки Internet Archive**<br>Модульный тест | Страницы записей и файлов распознаны, страница поиска исключена<br>[`test_parse_item_url`](tests/test_archive_org.py#L92) |
| **Один трек с готовой MP3-копией**<br>Модульный тест | Выбрана копия, сохранены название, исполнитель и лицензия<br>[`test_single_original_prefers_mp3_derivative`](tests/test_archive_org.py#L100) |
| **Ссылка на конкретный файл**<br>Модульный тест | Выбран именно этот файл<br>[`test_link_to_specific_file_is_used_as_is`](tests/test_archive_org.py#L113) |
| **В записи несколько треков**<br>Модульный тест | Предложен список для выбора<br>[`test_album_offers_its_tracks`](tests/test_archive_org.py#L128) |
| **Альбом с номерами треков**<br>Модульный тест | Список по порядку с длительностью и ссылками на MP3<br>[`test_album_tracks_are_ordered_and_use_mp3_copies`](tests/test_archive_org.py#L139) |
| **Для оригинала есть MP3-копия**<br>Модульный тест | В списке видны формат и размер оригинала<br>[`test_album_shows_format_and_size_of_originals`](tests/test_archive_org.py#L148) |
| **У файлов нет номеров треков**<br>Модульный тест | При сортировке «Part 2» идёт раньше «Part 10»<br>[`test_album_without_track_numbers_is_sorted_naturally`](tests/test_archive_org.py#L157) |
| **У MP3-копии нет тегов**<br>Модульный тест | Сохранено название выбранного трека<br>[`test_chosen_album_track_keeps_its_name`](tests/test_archive_org.py#L164) |
| **Ссылка на коллекцию**<br>Модульный тест | Отказ с пояснением, что целая подборка не поддерживается<br>[`test_collection_rejected`](tests/test_archive_org.py#L172) |
| **Записи нет в архиве**<br>Модульный тест | Бот сообщает, что аудио не найдено<br>[`test_missing_item`](tests/test_archive_org.py#L179) |
| **Ссылка на картинку**<br>Модульный тест | Файл отклонён как неподходящий для аудио<br>[`test_non_audio_file_link`](tests/test_archive_org.py#L186) |
| **У Opus нет сведений о лицензии**<br>Модульный тест | Название и исполнитель взяты из имени файла<br>[`test_opus_file_without_license`](tests/test_archive_org.py#L193) |
| **Сборник Opus**<br>Модульный тест | В списке треков показаны исполнители из имён файлов<br>[`test_opus_soundtrack_offers_tracks_with_artists`](tests/test_archive_org.py#L204) |
| **Название начинается с имени исполнителя**<br>Модульный тест | Дубликат имени убран<br>[`test_artist_prefix_removed_from_title`](tests/test_archive_org.py#L210) |
| **Несколько авторов и общественное достояние**<br>Модульный тест | Авторы и лицензия указаны корректно<br>[`test_public_domain_and_list_creator`](tests/test_archive_org.py#L216) |

</details>

<a id="cases-test-config-i18n"></a>

### Настройки и переводы

[`tests/test_config_i18n.py`](tests/test_config_i18n.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (11)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Число параллельных задач задано в трёх местах**<br>Модульный тест | Выбрано 5 из переменных окружения<br>[`test_env_overrides_toml_and_dotenv`](tests/test_config_i18n.py#L11) |
| **Токен записан в config.toml**<br>Модульный тест | Конфигурация отклонена, секрет нужно хранить в окружении или .env<br>[`test_secret_in_toml_rejected`](tests/test_config_i18n.py#L23) |
| **Нет BOT_TOKEN**<br>Модульный тест | Запуск без токена запрещён<br>[`test_token_required`](tests/test_config_i18n.py#L31) |
| **Настройки проекта**<br>Модульный тест | Файл читается, лимит MP3 равен 50 000 000 байт<br>[`test_project_config_is_valid`](tests/test_config_i18n.py#L37) |
| **Русский и английский переводы**<br>Модульный тест | Совпадают все ключи сообщений<br>[`test_catalogs_have_same_keys`](tests/test_config_i18n.py#L45) |
| **Ошибки бота**<br>Модульный тест | Для каждого кода есть сообщение на обоих языках<br>[`test_all_error_codes_translated`](tests/test_config_i18n.py#L53) |
| **Обе раскладки меню**<br>Модульный тест | Кнопки различимы, подсказка помещается в 64 символа<br>[`test_buttons_are_distinct_and_fit_limits`](tests/test_config_i18n.py#L67) |
| **Тексты с названиями кнопок**<br>Модульный тест | Подставлены подписи без служебных шаблонов<br>[`test_texts_have_no_unfilled_button_placeholders`](tests/test_config_i18n.py#L84) |
| **Справка, язык русский**<br>Модульный тест | Контакт владельца виден только при заполненной настройке<br>[`test_help_contact_only_when_set`](tests/test_config_i18n.py#L98) |
| **Справка, язык английский**<br>Модульный тест | Контакт владельца виден только при заполненной настройке<br>[`test_help_contact_only_when_set`](tests/test_config_i18n.py#L98) |
| **Выбор языка при первом входе**<br>Модульный тест | Русский для русскоязычного пользователя, иначе английский<br>[`test_pick_language`](tests/test_config_i18n.py#L112) |

</details>

<a id="cases-test-instance"></a>

### Запуск и перезапуск

[`tests/test_instance.py`](tests/test_instance.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (5)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Второй запуск с тем же файлом блокировки**<br>Модульный тест | Отказ до завершения первого экземпляра<br>[`test_second_instance_is_refused`](tests/test_instance.py#L12) |
| **Два сбоя подряд**<br>Модульный тест | Перезапуск через 5 и 15 с, после штатной остановки повторов нет<br>[`test_restart_after_crash_then_clean_exit`](tests/test_instance.py#L24) |
| **При запуске нет сети**<br>Интеграционный тест | После восстановления связи бот возобновляет работу<br>[`test_real_run_recovers_after_network_failure_at_start`](tests/test_instance.py#L45) |
| **Повторный запуск**<br>Интеграционный тест | Обработчики можно зарегистрировать заново<br>[`test_dispatcher_can_be_built_repeatedly`](tests/test_instance.py#L94) |
| **Telegram отклоняет токен**<br>Модульный тест | Автоматические перезапуски прекращаются<br>[`test_invalid_token_stops_restarts`](tests/test_instance.py#L108) |

</details>

<a id="cases-test-jamendo"></a>

### Jamendo

[`tests/test_jamendo.py`](tests/test_jamendo.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (11)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Ссылки Jamendo**<br>Модульный тест | Различаются отдельный трек, альбом и плейлист<br>[`test_parse_page_url`](tests/test_jamendo.py#L57) |
| **Нет ключа Jamendo**<br>Интеграционный тест | Источник отключён<br>[`test_disabled_without_client_id`](tests/test_jamendo.py#L67) |
| **Ответ Jamendo о треке**<br>Модульный тест | Получены ссылка, название, исполнитель, лицензия и обложка<br>[`test_resolve_track`](tests/test_jamendo.py#L78) |
| **В альбоме есть запрет на скачивание части треков**<br>Модульный тест | Показаны только разрешённые треки в правильном порядке<br>[`test_album_offers_its_tracks`](tests/test_jamendo.py#L101) |
| **Альбом из одного трека**<br>Модульный тест | Сразу выбран единственный трек<br>[`test_single_track_album_is_downloaded_at_once`](tests/test_jamendo.py#L116) |
| **Весь альбом закрыт для скачивания**<br>Модульный тест | Отказ по ограничению автора<br>[`test_album_without_downloads_is_refused`](tests/test_jamendo.py#L123) |
| **Ссылка на плейлист**<br>Модульный тест | Бот отклоняет загрузку подборки<br>[`test_playlist_is_refused`](tests/test_jamendo.py#L131) |
| **Автор запретил скачивание трека**<br>Модульный тест | Загрузка отклонена<br>[`test_download_not_allowed`](tests/test_jamendo.py#L139) |
| **Jamendo вернул ошибку**<br>Модульный тест | Сообщение о сбое без раскрытия ключа доступа<br>[`test_api_error`](tests/test_jamendo.py#L148) |
| **Три пустых ответа Jamendo**<br>Модульный тест | Поиск завершён, аудио не найдено<br>[`test_track_not_found_after_retries`](tests/test_jamendo.py#L158) |
| **Первый ответ пуст**<br>Модульный тест | После повтора трек найден<br>[`test_spurious_empty_answer_is_retried`](tests/test_jamendo.py#L168) |

</details>

<a id="cases-test-jobs"></a>

### Загрузка, обработка и отправка аудио

[`tests/test_jobs.py`](tests/test_jobs.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (11)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Ссылка на WAV**<br>Интеграционный тест | Отправлен MP3 с метаданными и подписью, временные файлы удалены<br>[`test_wav_converted_and_sent`](tests/test_jobs.py#L138) |
| **MP3 подготовлен**<br>Интеграционный тест | Перед отправкой остались результат и обложка<br>[`test_only_needed_files_remain_for_upload`](tests/test_jobs.py#L176) |
| **Ошибка записи тегов**<br>Интеграционный тест | Отправлен исходный MP3, незаконченная копия удалена<br>[`test_only_needed_files_remain_for_upload`](tests/test_jobs.py#L176) |
| **Ссылка на альбом и выбор трека**<br>Интеграционный тест | Отправлен именно выбранный MP3<br>[`test_album_is_offered_and_chosen_track_is_sent`](tests/test_jobs.py#L221) |
| **Запись длиннее допустимого времени конвертации**<br>Интеграционный тест | Отказ по длительности (E-DUR-LONG)<br>[`test_too_long_recording`](tests/test_jobs.py#L243) |
| **Готовый MP3 превысил лимит**<br>Интеграционный тест | Отказ по размеру (E-SIZE-FILE), временные файлы удалены<br>[`test_result_too_large`](tests/test_jobs.py#L254) |
| **Блокировка пользователя во время скачивания**<br>Интеграционный тест | Задание остановлено, файлы очищены<br>[`test_ban_during_download`](tests/test_jobs.py#L265) |
| **Обложка загружается медленно**<br>Интеграционный тест | Скачивание аудио идёт параллельно, при блокировке обе операции остановлены<br>[`test_cover_runs_concurrently_and_is_stopped_before_cleanup`](tests/test_jobs.py#L281) |
| **Пользователя заблокировали во время ожидания**<br>Интеграционный тест | Его задание снято с очереди<br>[`test_ban_removes_queued_job`](tests/test_jobs.py#L311) |
| **Одно место в очереди**<br>Интеграционный тест | Повтор от занятого пользователя отклонён, переполнение даёт E-QUEUE-FULL<br>[`test_one_active_job_per_user_and_queue_limit`](tests/test_jobs.py#L326) |
| **Две активные задачи и 20 ожидающих**<br>Интеграционный тест | 21-я отклонена, обе активные получают MP3, медиапроцессы идут по одному<br>[`test_two_downloads_and_twenty_waiting`](tests/test_jobs.py#L344) |

</details>

<a id="cases-test-media"></a>

### Проверка аудио и конвертация в MP3

[`tests/test_media.py`](tests/test_media.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (10)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Название с запрещёнными знаками или без тегов**<br>Модульный тест | Безопасное имя MP3 длиной до 100 символов<br>[`test_safe_filename`](tests/test_media.py#L15) |
| **Два медиапроцесса и прерывание первого**<br>Модульный тест | Инструменты работают по одному, второй получает освободившееся место<br>[`test_media_concurrency_and_interruption`](tests/test_media.py#L25) |
| **Ограничение нагрузки на процессор**<br>Интеграционный тест | Полученный звук совпадает с эталоном побайтно<br>[`test_audio_matches_default_threading`](tests/test_media.py#L56) |
| **Короткое тестовое аудио**<br>Интеграционный тест | Распознана длительность около 2 с, результат в формате MP3<br>[`test_probe_and_convert`](tests/test_media.py#L72) |
| **Тестовый файл in.opus**<br>Интеграционный тест | После конвертации анализатор подтверждает формат MP3<br>[`test_other_formats_converted`](tests/test_media.py#L97) |
| **Тестовый файл in.flac**<br>Интеграционный тест | После конвертации анализатор подтверждает формат MP3<br>[`test_other_formats_converted`](tests/test_media.py#L97) |
| **Тестовый файл in.ogg**<br>Интеграционный тест | После конвертации анализатор подтверждает формат MP3<br>[`test_other_formats_converted`](tests/test_media.py#L97) |
| **Тестовый файл in.m4a**<br>Интеграционный тест | После конвертации анализатор подтверждает формат MP3<br>[`test_other_formats_converted`](tests/test_media.py#L97) |
| **Запись тегов и обложки в MP3**<br>Интеграционный тест | Звуковые данные сохранены без перекодирования<br>[`test_retag_mp3_with_cover`](tests/test_media.py#L109) |
| **Файл без аудио**<br>Интеграционный тест | Анализатор возвращает ошибку формата (E-FMT)<br>[`test_probe_rejects_non_audio`](tests/test_media.py#L131) |

</details>

<a id="cases-test-net"></a>

### Скачивание, ограничения и перенаправления

[`tests/test_net.py`](tests/test_net.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (16)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Доступный аудиофайл**<br>Интеграционный тест | Файл скачан полностью<br>[`test_download_ok`](tests/test_net.py#L112) |
| **Сервер заранее указал слишком большой размер**<br>Интеграционный тест | Загрузка отклонена (E-SIZE-SOURCE)<br>[`test_size_limit_by_content_length`](tests/test_net.py#L119) |
| **Сервер не указал размер**<br>Интеграционный тест | При превышении лимита поток остановлен (E-SIZE-SOURCE)<br>[`test_size_limit_without_content_length`](tests/test_net.py#L126) |
| **Вместо аудио пришла веб-страница**<br>Интеграционный тест | Отказ по формату (E-FMT)<br>[`test_html_is_not_audio`](tests/test_net.py#L133) |
| **Для источника отключена проверка заголовка формата**<br>Интеграционный тест | Данные файла получены<br>[`test_content_type_check_can_be_disabled`](tests/test_net.py#L140) |
| **Перенаправление в частную сеть**<br>Интеграционный тест | Переход запрещён (E-URL-INVALID)<br>[`test_redirect_to_internal_address_is_blocked`](tests/test_net.py#L162) |
| **Перенаправление к служебному адресу облака**<br>Интеграционный тест | Переход запрещён (E-URL-INVALID)<br>[`test_redirect_to_internal_address_is_blocked`](tests/test_net.py#L162) |
| **Перенаправление на локальный IP**<br>Интеграционный тест | Переход запрещён (E-URL-INVALID)<br>[`test_redirect_to_ip_literal_is_blocked`](tests/test_net.py#L170) |
| **Перенаправление на заблокированный домен**<br>Интеграционный тест | Переход запрещён (E-URL-BLOCKED)<br>[`test_redirect_to_banned_domain`](tests/test_net.py#L178) |
| **Перенаправление на разрешённый адрес**<br>Интеграционный тест | Файл скачан<br>[`test_allowed_redirect`](tests/test_net.py#L186) |
| **Цепочка перенаправлений зациклилась**<br>Интеграционный тест | Переходы остановлены, загрузка прервана<br>[`test_redirect_loop_limited`](tests/test_net.py#L192) |
| **Временные сбои сервера**<br>Интеграционный тест | После трёх повторов загрузка прекращена (E-DL-FAIL)<br>[`test_retries_on_5xx`](tests/test_net.py#L199) |
| **Сервер сообщил, что файла нет (404)**<br>Интеграционный тест | Запрос не повторяется<br>[`test_no_retry_on_404`](tests/test_net.py#L207) |
| **Ответ источника разбит на части**<br>Интеграционный тест | Данные прочитаны полностью<br>[`test_get_json_reads_whole_streamed_body`](tests/test_net.py#L214) |
| **Ответ источника больше допустимого**<br>Интеграционный тест | Чтение остановлено (E-DL-FAIL)<br>[`test_get_json_size_limit`](tests/test_net.py#L220) |
| **Домен указывает на внутренний адрес**<br>Интеграционный тест | Обращение заблокировано (E-URL-INVALID)<br>[`test_internal_name_directly`](tests/test_net.py#L227) |

</details>

<a id="cases-test-storage-limits"></a>

### База данных и лимиты запросов

[`tests/test_storage_limits.py`](tests/test_storage_limits.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (9)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Пять запросов за первые 5 с, затем шестой**<br>Интеграционный тест | Отказ с паузой 55 с, после паузы запрос принят<br>[`test_rate_limit_per_minute`](tests/test_storage_limits.py#L36) |
| **Тестовый лимит 3 за сутки**<br>Интеграционный тест | Четвёртый запрос отклонён, через 24 часа доступ восстановлен<br>[`test_rate_limit_per_day`](tests/test_storage_limits.py#L51) |
| **Тестовый порог 3 нарушения**<br>Интеграционный тест | Блокировка на час начинается с третьего нарушения<br>[`test_auto_ban_after_violations`](tests/test_storage_limits.py#L64) |
| **Повторный вход**<br>Интеграционный тест | Сохранён выбранный язык<br>[`test_touch_user_keeps_language`](tests/test_storage_limits.py#L77) |
| **Перезапуск при незавершённых заданиях**<br>Интеграционный тест | Прерванные задания найдены и отмечены<br>[`test_interrupted_jobs`](tests/test_storage_limits.py#L85) |
| **Домен заблокирован и разблокирован**<br>Интеграционный тест | Список запретов обновляется в обоих случаях<br>[`test_domain_bans_cached`](tests/test_storage_limits.py#L100) |
| **Обновление старой базы и перезапуск**<br>Интеграционный тест | История загрузок сохраняется<br>[`test_history_migrates_existing_database_and_survives_restart`](tests/test_storage_limits.py#L110) |
| **Очистка базы**<br>Интеграционный тест | Устаревшие записи удалены, свежие сохранены<br>[`test_purge`](tests/test_storage_limits.py#L143) |
| **Недельная статистика**<br>Интеграционный тест | Показаны семь суток, неотправленное аудио исключено из объёма<br>[`test_stats_exclude_unsent_audio_and_count_seven_days`](tests/test_storage_limits.py#L153) |

</details>

<a id="cases-test-ui"></a>

### Меню и действия в чате

[`tests/test_ui.py`](tests/test_ui.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (38)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Первое нажатие «Запустить»**<br>Интеграционный тест | Команда скрыта, показаны приветствие и условия<br>[`test_start_message_is_removed_and_terms_shown`](tests/test_ui.py#L170) |
| **Первое сообщение без команды**<br>Интеграционный тест | Бот начинает знакомство и показывает условия<br>[`test_any_first_message_starts_dialog`](tests/test_ui.py#L185) |
| **Пользователь принял условия**<br>Интеграционный тест | Доступно меню управления<br>[`test_accepting_terms_shows_buttons`](tests/test_ui.py#L195) |
| **Повторный /start после согласия**<br>Интеграционный тест | Приветствие и меню без повторного запроса согласия<br>[`test_start_for_returning_user_shows_buttons`](tests/test_ui.py#L205) |
| **Подпись кнопки на другом языке**<br>Интеграционный тест | Действие распознано<br>[`test_buttons_work_in_both_languages`](tests/test_ui.py#L216) |
| **Неизвестная команда и справка во время загрузки**<br>Интеграционный тест | Меню доступно, задание продолжается<br>[`test_menu_during_active_download`](tests/test_ui.py#L232) |
| **Нажатие «О боте»**<br>Интеграционный тест | Показаны назначение и версия<br>[`test_about_button_describes_the_bot`](tests/test_ui.py#L250) |
| **Старая команда или кнопка удаления данных**<br>Интеграционный тест | Данные остаются, в меню такой кнопки нет<br>[`test_data_deletion_is_not_offered`](tests/test_ui.py#L275) |
| **Выбран английский язык**<br>Интеграционный тест | Текст и кнопки переключились на английский<br>[`test_language_button_switches_keyboard`](tests/test_ui.py#L287) |
| **Владелец открывает статистику и меняет язык**<br>Интеграционный тест | В обоих меню три ряда по две кнопки, статистика доступна<br>[`test_owner_gets_statistics_button`](tests/test_ui.py#L300) |
| **Обычный пользователь отправил «Статистика»**<br>Интеграционный тест | Отчёт владельца скрыт<br>[`test_statistics_button_text_from_other_user_is_ignored`](tests/test_ui.py#L319) |
| **Заблокированный пользователь обращается к боту**<br>Интеграционный тест | Справка доступна, список источников закрыт<br>[`test_banned_user_keeps_help`](tests/test_ui.py#L329) |
| **Ссылка на неподдерживаемый сервис**<br>Интеграционный тест | Объяснена причина отказа, меню доступно<br>[`test_link_rejection_keeps_buttons`](tests/test_ui.py#L341) |
| **Просмотр истории**<br>Интеграционный тест | До согласия показаны условия, без загрузок показано сообщение о пустой истории<br>[`test_history_requires_terms_and_handles_empty_list`](tests/test_ui.py#L366) |
| **Листание и повтор из истории**<br>Интеграционный тест | Используется исходная ссылка выбранной записи<br>[`test_history_pages_and_repeat_keep_original_track`](tests/test_ui.py#L384) |
| **Чужая, устаревшая или повреждённая кнопка истории**<br>Интеграционный тест | Повторная загрузка отклонена<br>[`test_history_rejects_foreign_expired_and_invalid_buttons`](tests/test_ui.py#L416) |
| **Повтор из истории**<br>Интеграционный тест | Заново проверяются согласие и текущая блокировка домена<br>[`test_history_checks_current_domain_ban_and_terms`](tests/test_ui.py#L437) |
| **Выбран трек в альбоме**<br>Интеграционный тест | Задание принято, список треков остаётся доступным<br>[`test_choosing_album_track_starts_its_download`](tests/test_ui.py#L452) |
| **Длинный альбом**<br>Интеграционный тест | Страницы листаются по кругу в обе стороны<br>[`test_album_pages_can_be_turned`](tests/test_ui.py#L466) |
| **Длинное название трека**<br>Модульный тест | Сокращено только название, длительность, формат и размер видны<br>[`test_track_button_shows_duration_format_and_size`](tests/test_ui.py#L480) |
| **Чужой или устаревший список**<br>Интеграционный тест | Бот просит прислать ссылку заново, задание не создано<br>[`test_outdated_or_foreign_album_list_is_refused`](tests/test_ui.py#L496) |
| **15 нажатий на трек подряд**<br>Интеграционный тест | Одно задание и 14 подсказок без блокировки<br>[`test_choosing_several_tracks_at_once_is_not_punished`](tests/test_ui.py#L510) |
| **Три альбома при лимите памяти в два списка**<br>Модульный тест | Самый старый список удалён<br>[`test_only_recent_album_lists_are_kept`](tests/test_ui.py#L522) |
| **При запуске бота**<br>Интеграционный тест | Прежнее меню команд Telegram очищено<br>[`test_command_menu_is_removed`](tests/test_ui.py#L531) |
| **Нажатие кнопки под сообщением**<br>Интеграционный тест | Бот подтверждает нажатие в Telegram<br>[`test_callbacks_are_answered`](tests/test_ui.py#L542) |
| **Старая кнопка поиска или название трека**<br>Интеграционный тест | Обновлено меню без сетевого поиска<br>[`test_old_search_button_and_title_refresh_keyboard_without_network`](tests/test_ui.py#L551) |
| **Старая кнопка результата поиска**<br>Интеграционный тест | Загрузка не запускается<br>[`test_expired_search_buttons_cannot_submit_jobs`](tests/test_ui.py#L574) |
| **Запрос подробной статистики**<br>Интеграционный тест | Отчёт получает только владелец<br>[`test_extended_statistics_only_for_owner`](tests/test_ui.py#L585) |
| **Статистика на английском**<br>Интеграционный тест | Семь суточных значений показаны цифрами<br>[`test_weekly_downloads_are_plain_numbers_in_english`](tests/test_ui.py#L607) |
| **Жалоба со ссылкой до согласия, язык русский**<br>Интеграционный тест | Владелец получает одно сообщение, загрузки нет<br>[`test_contact_links_are_not_downloaded`](tests/test_ui.py#L621) |
| **Жалоба со ссылкой до согласия, язык английский**<br>Интеграционный тест | Владелец получает одно сообщение, загрузки нет<br>[`test_contact_links_are_not_downloaded`](tests/test_ui.py#L621) |
| **Блокировка и обращения через 59 и 60 секунд**<br>Интеграционный тест | Связь доступна, повтор разрешён ровно через минуту<br>[`test_contact_rate_window`](tests/test_ui.py#L640) |
| **Локальная ссылка, язык русский**<br>Интеграционный тест | Бот объясняет запрет внутренних адресов до обращения к источнику<br>[`test_local_address_explained`](tests/test_ui.py#L654) |
| **Локальная ссылка, язык английский**<br>Интеграционный тест | Бот объясняет запрет внутренних адресов до обращения к источнику<br>[`test_local_address_explained`](tests/test_ui.py#L654) |
| **Кнопка жалобы, язык русский**<br>Интеграционный тест | Ответ со ссылкой передан владельцу целиком, загрузки и повторной отправки нет<br>[`test_complaint_button_and_delivery`](tests/test_ui.py#L666) |
| **Кнопка жалобы, язык английский**<br>Интеграционный тест | Ответ со ссылкой передан владельцу целиком, загрузки и повторной отправки нет<br>[`test_complaint_button_and_delivery`](tests/test_ui.py#L666) |
| **Поле жалобы закрыто**<br>Интеграционный тест | Справка и обычная ссылка работают, владельцу ничего не передано<br>[`test_complaint_does_not_capture_regular_messages`](tests/test_ui.py#L693) |
| **Пользователь заблокирован**<br>Интеграционный тест | Можно исправить жалобу из 1501 символа и отправить 1500, загрузка закрыта<br>[`test_banned_user_can_correct_complaint`](tests/test_ui.py#L709) |

</details>

<a id="cases-test-unit-boundaries"></a>

### Ошибки источников, адресов и запуска

[`tests/test_unit_boundaries.py`](tests/test_unit_boundaries.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (12)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Имитация занятого файла в POSIX**<br>Модульный тест | Отказ без ожидания, повторное освобождение безопасно<br>[`test_posix_lock_is_nonblocking_and_release_idempotent`](tests/test_unit_boundaries.py#L26) |
| **Отсутствует основной перевод**<br>Модульный тест | Запуск остановлен с указанием файла<br>[`test_missing_translation_stops_startup`](tests/test_unit_boundaries.py#L42) |
| **Jamendo вернул список вместо объекта**<br>Модульный тест | Ошибка ответа источника (E-DL-FAIL)<br>[`test_invalid_response_is_not_a_missing_track`](tests/test_unit_boundaries.py#L62) |
| **Jamendo вернул неверные заголовки**<br>Модульный тест | Ошибка ответа источника (E-DL-FAIL)<br>[`test_invalid_response_is_not_a_missing_track`](tests/test_unit_boundaries.py#L62) |
| **Jamendo вернул текст вместо списка треков**<br>Модульный тест | Ошибка ответа источника (E-DL-FAIL)<br>[`test_invalid_response_is_not_a_missing_track`](tests/test_unit_boundaries.py#L62) |
| **Чужая ссылка у обработчика Jamendo**<br>Модульный тест | Отказ без обращения к API<br>[`test_unrelated_page_never_calls_source_api`](tests/test_unit_boundaries.py#L80) |
| **Чужая ссылка у обработчика Commons**<br>Модульный тест | Отказ без обращения к API<br>[`test_unrelated_page_never_calls_source_api`](tests/test_unit_boundaries.py#L80) |
| **Справочная страница Commons и разметка в метаданных**<br>Модульный тест | Страница исключена, текст очищен<br>[`test_commons_rejects_unrelated_pages_and_normalizes_metadata`](tests/test_unit_boundaries.py#L88) |
| **Нет имени сайта в ссылке**<br>Модульный тест | Отказ из-за некорректного адреса (E-URL-INVALID)<br>[`test_malformed_authority`](tests/test_unit_boundaries.py#L109) |
| **Слово вместо номера порта**<br>Модульный тест | Ссылка отклонена (E-URL-INVALID)<br>[`test_malformed_authority`](tests/test_unit_boundaries.py#L109) |
| **В адресе не закрыта квадратная скобка**<br>Модульный тест | Ссылка отклонена (E-URL-INVALID)<br>[`test_malformed_authority`](tests/test_unit_boundaries.py#L109) |
| **Некорректный домен, специальный IPv6 и публичный IPv4**<br>Модульный тест | Разрешён только публичный адрес<br>[`test_literal_address_validation_is_offline`](tests/test_unit_boundaries.py#L115) |

</details>

<a id="cases-test-unit-handlers"></a>

### Команды, история и права доступа

[`tests/test_unit_handlers.py`](tests/test_unit_handlers.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (46)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **До принятия условий**<br>Модульный тест | Показаны ссылки на документы, после согласия доступна «История»<br>[`test_welcome_and_terms_gate`](tests/test_unit_handlers.py#L62) |
| **Текст без ссылки, язык русский**<br>Модульный тест | В подсказке есть пример адреса аудиофайла<br>[`test_missing_url_has_example`](tests/test_unit_handlers.py#L81) |
| **Текст без ссылки, язык английский**<br>Модульный тест | В подсказке есть пример адреса аудиофайла<br>[`test_missing_url_has_example`](tests/test_unit_handlers.py#L81) |
| **Кнопки справки, источников и языка**<br>Модульный тест | Действия распознаны, неизвестный язык проигнорирован<br>[`test_button_bindings_and_locale`](tests/test_unit_handlers.py#L91) |
| **Адреса документов пусты, язык русский**<br>Модульный тест | Показан текст условий без пустых ссылок<br>[`test_terms_without_published_pages`](tests/test_unit_handlers.py#L121) |
| **Адреса документов пусты, язык английский**<br>Модульный тест | Показан текст условий без пустых ссылок<br>[`test_terms_without_published_pages`](tests/test_unit_handlers.py#L121) |
| **Исходное сообщение удалено**<br>Модульный тест | Согласие и язык сохранены без попытки изменить сообщение<br>[`test_callback_message_was_removed`](tests/test_unit_handlers.py#L128) |
| **Не удалось записать задание в базу**<br>Модульный тест | Место освобождено, работа не запущена<br>[`test_failed_insert_releases_unpersisted_job`](tests/test_unit_handlers.py#L141) |
| **Локальный адрес, затем корректная ссылка**<br>Модульный тест | Отказ без штрафа, вторая ссылка принята без ожидания<br>[`test_immediate_download_and_invalid_input_do_not_penalize_user`](tests/test_unit_handlers.py#L153) |
| **Страница истории исчезла при листании**<br>Модульный тест | Предупреждение об устаревшем списке<br>[`test_history_page_expired_between_clicks`](tests/test_unit_handlers.py#L168) |
| **Длинное имя в истории**<br>Модульный тест | Подпись сокращена, параметры ссылки скрыты, номер записи сохранён<br>[`test_history_hides_query_and_preserves_identity_on_truncation`](tests/test_unit_handlers.py#L179) |
| **Две ссылки в сообщении**<br>Модульный тест | Принята первая, указано место 2 в очереди без кнопок под статусом<br>[`test_reservation_rolls_back_or_activates`](tests/test_unit_handlers.py#L198) |
| **Пользователь уже занят**<br>Модульный тест | Новый запрос отклонён, нарушение учтено<br>[`test_reservation_rolls_back_or_activates`](tests/test_unit_handlers.py#L198) |
| **Не удалось подтвердить приём**<br>Модульный тест | Место освобождено, в базе отмечен сбой<br>[`test_reservation_rolls_back_or_activates`](tests/test_unit_handlers.py#L198) |
| **Неизвестная команда во время загрузки**<br>Модульный тест | Бот подсказывает, где меню, и не меняет задание<br>[`test_unknown_command_does_not_affect_active_job`](tests/test_unit_handlers.py#L221) |
| **Повтор из истории**<br>Модульный тест | Проверяются владелец, срок хранения и занятость пользователя<br>[`test_history_page_and_repeat_revalidate_owner`](tests/test_unit_handlers.py#L233) |
| **Кнопка с недопустимым номером «bad»**<br>Модульный тест | Показано предупреждение, задание не запущено<br>[`test_reject_invalid_buttons`](tests/test_unit_handlers.py#L260) |
| **Кнопка с недопустимым номером «-1»**<br>Модульный тест | Показано предупреждение, задание не запущено<br>[`test_reject_invalid_buttons`](tests/test_unit_handlers.py#L260) |
| **Кнопка с недопустимым номером «18446744073709551616»**<br>Модульный тест | Показано предупреждение, задание не запущено<br>[`test_reject_invalid_buttons`](tests/test_unit_handlers.py#L260) |
| **Девятый трек альбома**<br>Модульный тест | Запущена загрузка по ссылке выбранного трека<br>[`test_album_selection_keeps_own_link`](tests/test_unit_handlers.py#L277) |
| **Сообщение из группы**<br>Модульный тест | Команда проигнорирована, профиль не создан<br>[`test_middleware_access`](tests/test_unit_handlers.py#L310) |
| **Сообщение другого бота**<br>Модульный тест | Команда проигнорирована, профиль не создан<br>[`test_middleware_access`](tests/test_unit_handlers.py#L310) |
| **Сообщение заблокированного пользователя**<br>Модульный тест | Получен отказ, команда не выполнена<br>[`test_middleware_access`](tests/test_unit_handlers.py#L310) |
| **Кнопку нажал заблокированный пользователь**<br>Модульный тест | Получено уведомление, действие запрещено<br>[`test_middleware_access`](tests/test_unit_handlers.py#L310) |
| **Заблокированный пользователь запросил справку**<br>Модульный тест | Справка доступна<br>[`test_middleware_access`](tests/test_unit_handlers.py#L310) |
| **Личное сообщение обычного пользователя**<br>Модульный тест | Обработчик получает профиль и язык<br>[`test_middleware_access`](tests/test_unit_handlers.py#L310) |
| **Служебное событие без сообщения**<br>Модульный тест | Передано дальше без обновления профиля<br>[`test_middleware_access`](tests/test_unit_handlers.py#L310) |
| **Команда /ban без аргументов**<br>Модульный тест | Показана подсказка, база не изменена<br>[`test_admin_invalid_input`](tests/test_unit_handlers.py#L338) |
| **Команда /unban без аргументов**<br>Модульный тест | Показана подсказка, база не изменена<br>[`test_admin_invalid_input`](tests/test_unit_handlers.py#L338) |
| **Команда /ban_domain без аргументов**<br>Модульный тест | Показана подсказка, база не изменена<br>[`test_admin_invalid_input`](tests/test_unit_handlers.py#L338) |
| **Команда /unban_domain без аргументов**<br>Модульный тест | Показана подсказка, база не изменена<br>[`test_admin_invalid_input`](tests/test_unit_handlers.py#L338) |
| **/ban 13 2**<br>Модульный тест | Пользователь 13 заблокирован на 2 часа, его задание прервано<br>[`test_admin_target_and_duration`](tests/test_unit_handlers.py#L360) |
| **/ban 13**<br>Модульный тест | Бессрочная блокировка пользователя 13 и прерывание его задания<br>[`test_admin_target_and_duration`](tests/test_unit_handlers.py#L360) |
| **/unban 13**<br>Модульный тест | Вызвано снятие блокировки пользователя 13<br>[`test_admin_target_and_duration`](tests/test_unit_handlers.py#L360) |
| **/ban_domain FILES.EXAMPLE**<br>Модульный тест | Домен приведён к нижнему регистру, его задания прерваны<br>[`test_admin_target_and_duration`](tests/test_unit_handlers.py#L360) |
| **/unban_domain files.example**<br>Модульный тест | Вызвано снятие запрета домена<br>[`test_admin_target_and_duration`](tests/test_unit_handlers.py#L360) |
| **2 отправки, 1 ошибка и 5 отказов**<br>Модульный тест | Доля успеха 66,7%, отказы учтены отдельно<br>[`test_admin_report_excludes_rejections_from_success`](tests/test_unit_handlers.py#L378) |
| **Обращение без текста**<br>Модульный тест | Инструкция, контакт и предупреждение о передаче ID<br>[`test_contact_owner`](tests/test_unit_handlers.py#L417) |
| **Владелец не задан**<br>Модульный тест | Обращение не отправлено<br>[`test_contact_owner`](tests/test_unit_handlers.py#L417) |
| **Обращение из 1501 символа**<br>Модульный тест | Просьба сократить текст, сообщение не передано<br>[`test_contact_owner`](tests/test_unit_handlers.py#L417) |
| **Повторное обращение менее чем через минуту**<br>Модульный тест | Владелец не получает дубль<br>[`test_contact_owner`](tests/test_unit_handlers.py#L417) |
| **Ошибка Telegram**<br>Модульный тест | Пользователь видит причину недоставки и может повторить<br>[`test_contact_owner`](tests/test_unit_handlers.py#L417) |
| **Ровно 1500 символов в обращении**<br>Модульный тест | Владелец получает весь текст<br>[`test_contact_owner`](tests/test_unit_handlers.py#L417) |
| **Ссылка из документов**<br>Модульный тест | Показана инструкция, владельцу ничего не отправлено<br>[`test_contact_deep_link`](tests/test_unit_handlers.py#L437) |
| **Подача жалобы**<br>Модульный тест | Текст передаётся только при явном ответе на запрос этого бота<br>[`test_complaint_requires_an_explicit_reply`](tests/test_unit_handlers.py#L449) |
| **Нет текста**<br>Модульный тест | Повторный запрос жалобы, нет владельца → понятное сообщение без пересылки<br>[`test_complaint_missing_text_or_owner`](tests/test_unit_handlers.py#L464) |

</details>

<a id="cases-test-unit-lifecycle"></a>

### Запуск, очистка и восстановление

[`tests/test_unit_lifecycle.py`](tests/test_unit_lifecycle.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (17)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Штатное завершение**<br>Модульный тест | Блокировка снята, код выхода 0<br>[`test_exit_releases_lock`](tests/test_unit_lifecycle.py#L31) |
| **Неверные настройки**<br>Модульный тест | Запуск остановлен с пояснением и кодом 2<br>[`test_exit_releases_lock`](tests/test_unit_lifecycle.py#L31) |
| **Другой экземпляр уже работает**<br>Модульный тест | Запуск остановлен с пояснением и кодом 3<br>[`test_exit_releases_lock`](tests/test_unit_lifecycle.py#L31) |
| **Аварийное завершение**<br>Модульный тест | Блокировка снята, код выхода 1<br>[`test_exit_releases_lock`](tests/test_unit_lifecycle.py#L31) |
| **Журналы запуска и работы**<br>Модульный тест | Сообщения не дублируются, секреты скрыты<br>[`test_startup_and_runtime_logs`](tests/test_unit_lifecycle.py#L53) |
| **Владелец не задан**<br>Модульный тест | Подключены только пользовательские команды<br>[`test_build_dispatch_routes`](tests/test_unit_lifecycle.py#L85) |
| **Владелец задан**<br>Модульный тест | Подключены команды пользователя и администратора<br>[`test_build_dispatch_routes`](tests/test_unit_lifecycle.py#L85) |
| **Владелец задан, FFmpeg недоступен**<br>Модульный тест | Сбой зарегистрирован, ресурсы освобождены<br>[`test_startup_shutdown_contract`](tests/test_unit_lifecycle.py#L106) |
| **Владелец задан, FFmpeg доступен**<br>Модульный тест | Запуск без предупреждения, ресурсы освобождены<br>[`test_startup_shutdown_contract`](tests/test_unit_lifecycle.py#L106) |
| **Владелец не задан, FFmpeg недоступен**<br>Модульный тест | Нет отправки оповещения, штатная остановка<br>[`test_startup_shutdown_contract`](tests/test_unit_lifecycle.py#L106) |
| **Владелец не задан, FFmpeg доступен**<br>Модульный тест | Запуск и остановка без подключения уведомлений<br>[`test_startup_shutdown_contract`](tests/test_unit_lifecycle.py#L106) |
| **Сбой очистки, уведомления включены**<br>Модульный тест | Владелец предупреждён, следующий цикл выполняется<br>[`test_maintenance_survives_error`](tests/test_unit_lifecycle.py#L151) |
| **Сбой очистки, уведомления отключены**<br>Модульный тест | Следующий цикл выполняется без оповещения<br>[`test_maintenance_survives_error`](tests/test_unit_lifecycle.py#L151) |
| **Одному пользователю не удалось отправить уведомление**<br>Модульный тест | Следующий получает сообщение о перезапуске<br>[`test_clear_and_notify_next_user_after_error`](tests/test_unit_lifecycle.py#L166) |
| **Связь вернулась через 299 с, порог 300 с**<br>Модульный тест | Оповещения нет<br>[`test_recovery_alert_boundary`](tests/test_unit_lifecycle.py#L187) |
| **Связь вернулась ровно через 300 с**<br>Модульный тест | Подготовлено одно оповещение<br>[`test_recovery_alert_boundary`](tests/test_unit_lifecycle.py#L187) |
| **Связь вернулась через 301 с, порог превышен**<br>Модульный тест | Подготовлено одно оповещение<br>[`test_recovery_alert_boundary`](tests/test_unit_lifecycle.py#L187) |

</details>

<a id="cases-test-unit-media"></a>

### Обработка медиафайлов и настройки

[`tests/test_unit_media.py`](tests/test_unit_media.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (24)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Утилита завершилась штатно**<br>Модульный тест | Результат получен без принудительной остановки<br>[`test_reap_media_process`](tests/test_unit_media.py#L35) |
| **Время работы утилиты истекло**<br>Модульный тест | Процесс остановлен, завершение подтверждено<br>[`test_reap_media_process`](tests/test_unit_media.py#L35) |
| **Операция прервана**<br>Модульный тест | Процесс остановлен, исключение передано вызывающему коду<br>[`test_reap_media_process`](tests/test_unit_media.py#L35) |
| **Анализатор завершился с кодом 1**<br>Модульный тест | Файл отклонён (E-FMT)<br>[`test_bad_probe`](tests/test_unit_media.py#L66) |
| **Анализатор вернул повреждённые данные**<br>Модульный тест | Файл отклонён (E-FMT)<br>[`test_bad_probe`](tests/test_unit_media.py#L66) |
| **В ответе анализатора нет аудиопотока**<br>Модульный тест | Неподходящий формат (E-FMT)<br>[`test_bad_probe`](tests/test_unit_media.py#L66) |
| **Анализатор не удалось запустить**<br>Модульный тест | Ошибка обработки (E-CV-FAIL)<br>[`test_bad_probe`](tests/test_unit_media.py#L66) |
| **Истекло время анализа**<br>Модульный тест | Файл отклонён (E-FMT)<br>[`test_bad_probe`](tests/test_unit_media.py#L66) |
| **Неизвестная длительность и ошибка обложки**<br>Модульный тест | Время взято из аудио, теги записаны без перекодирования<br>[`test_probe_duration_fallback_and_retag`](tests/test_unit_media.py#L75) |
| **FFmpeg не запускается**<br>Модульный тест | Одна попытка при 192 кбит/с и сообщение об ошибке<br>[`test_conversion_failure_preserves_bitrate`](tests/test_unit_media.py#L108) |
| **Время конвертации истекло**<br>Модульный тест | Ошибка без повторов с пониженным битрейтом<br>[`test_conversion_failure_preserves_bitrate`](tests/test_unit_media.py#L108) |
| **FFmpeg завершился с кодом 3**<br>Модульный тест | Ошибка без снижения битрейта 192 кбит/с<br>[`test_conversion_failure_preserves_bitrate`](tests/test_unit_media.py#L108) |
| **Обложка на байт меньше лимита**<br>Модульный тест | Сохранена с первой попытки<br>[`test_thumbnail_exact_size`](tests/test_unit_media.py#L126) |
| **Обложка ровно на пределе размера**<br>Модульный тест | Сохранена с первой попытки<br>[`test_thumbnail_exact_size`](tests/test_unit_media.py#L126) |
| **Обложка превышает лимит на байт**<br>Модульный тест | Удалена после четырёх попыток уменьшения<br>[`test_thumbnail_exact_size`](tests/test_unit_media.py#L126) |
| **Поиск источников**<br>Модульный тест | Только включённый обработчик принимает подходящую ссылку<br>[`test_registry_discovery_without_external_sources`](tests/test_unit_media.py#L136) |
| **Прямая ссылка на FLAC**<br>Модульный тест | Определены исполнитель и название, неизвестный источник отклонён<br>[`test_direct_names_and_classification`](tests/test_unit_media.py#L159) |
| **Незавершённая строка «malformed =»**<br>Модульный тест | Настройки отклонены из-за ошибки синтаксиса<br>[`test_invalid_config`](tests/test_unit_media.py#L184) |
| **Ноль исполнителей (workers = 0)**<br>Модульный тест | Настройки отклонены, требуется хотя бы один<br>[`test_invalid_config`](tests/test_unit_media.py#L184) |
| **Отрицательная длина очереди (queue_max = -1)**<br>Модульный тест | Настройки отклонены, минимум 1<br>[`test_invalid_config`](tests/test_unit_media.py#L184) |
| **Неизвестный параметр extra=1**<br>Модульный тест | Настройки отклонены<br>[`test_invalid_config`](tests/test_unit_media.py#L184) |
| **Число вместо списка доменов (streaming_blocklist = 1)**<br>Модульный тест | Настройки отклонены<br>[`test_invalid_config`](tests/test_unit_media.py#L184) |
| **Текст вместо числа исполнителей (workers = "many")**<br>Модульный тест | Настройки отклонены<br>[`test_invalid_config`](tests/test_unit_media.py#L184) |
| **Настройки из окружения и файла**<br>Модульный тест | Приоритет и типы значений сохранены<br>[`test_types_and_precedence`](tests/test_unit_media.py#L191) |

</details>

<a id="cases-test-unit-queue"></a>

### Очередь и блокировки

[`tests/test_unit_queue.py`](tests/test_unit_queue.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (15)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **20 заданий в очереди**<br>Модульный тест | Лишнее задание отклонено, блокировки освобождают места в очереди<br>[`test_queue_limit_and_admin_blocks`](tests/test_unit_queue.py#L61) |
| **Обычная загрузка**<br>Модульный тест | MP3 отправлен с названием, исполнителем и подписью<br>[`test_pipeline_outcomes`](tests/test_unit_queue.py#L114) |
| **Трек длиннее 34 мин на 0,01 с**<br>Модульный тест | Конвертация не запущена (E-DUR-LONG)<br>[`test_pipeline_outcomes`](tests/test_unit_queue.py#L114) |
| **Домен заблокирован**<br>Модульный тест | Скачивание не началось (E-URL-BLOCKED)<br>[`test_pipeline_outcomes`](tests/test_unit_queue.py#L114) |
| **Заявленный размер исходника на 1 байт больше лимита**<br>Модульный тест | Отказ до скачивания (E-SIZE-SOURCE)<br>[`test_pipeline_outcomes`](tests/test_unit_queue.py#L114) |
| **Исходный MP3 весит 50 000 001 байт**<br>Модульный тест | Отправка запрещена (E-SIZE-FILE)<br>[`test_pipeline_outcomes`](tests/test_unit_queue.py#L114) |
| **После конвертации MP3 весит 50 000 001 байт**<br>Модульный тест | Отправка запрещена (E-SIZE-FILE)<br>[`test_pipeline_outcomes`](tests/test_unit_queue.py#L114) |
| **Telegram отклонил файл**<br>Модульный тест | Зафиксирован сбой отправки (E-SEND-FAIL)<br>[`test_pipeline_outcomes`](tests/test_unit_queue.py#L114) |
| **Неожиданный сбой анализа аудио**<br>Модульный тест | Задание завершено с ошибкой, владелец предупреждён (E-INTERNAL)<br>[`test_pipeline_outcomes`](tests/test_unit_queue.py#L114) |
| **Не удалось записать теги MP3**<br>Модульный тест | Аудио всё равно отправлено<br>[`test_pipeline_outcomes`](tests/test_unit_queue.py#L114) |
| **Не удалось подготовить обложку**<br>Модульный тест | MP3 отправлен без обложки<br>[`test_pipeline_outcomes`](tests/test_unit_queue.py#L114) |
| **Ошибка базы при показе альбома**<br>Модульный тест | Список доступен, аудио не отправлено, сбой передан владельцу<br>[`test_album_and_db_failure`](tests/test_unit_queue.py#L171) |
| **Владелец заблокировал пользователя**<br>Модульный тест | Зафиксирована причина E-BANNED, временная папка удалена<br>[`test_worker_interruption_and_cleanup`](tests/test_unit_queue.py#L192) |
| **Остановка бота во время загрузки**<br>Модульный тест | Папка удалена, запись сохранена для уведомления<br>[`test_worker_interruption_and_cleanup`](tests/test_unit_queue.py#L192) |
| **Удаление временных файлов**<br>Модульный тест | Старые каталоги очищены, активные задания сохранены<br>[`test_cleanup_protects_active_and_recent_jobs`](tests/test_unit_queue.py#L221) |

</details>

<a id="cases-test-unit-storage"></a>

### Хранение записей и сроки действия

[`tests/test_unit_storage.py`](tests/test_unit_storage.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (11)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **В старой базе нет названия трека**<br>Модульный тест | Поле добавлено и блокировки доменов загружены<br>[`test_open_migrates_missing_column_then_loads_domains`](tests/test_unit_storage.py#L53) |
| **Окончание блокировки**<br>Модульный тест | За мгновение до срока запрет действует, в момент истечения доступ открыт<br>[`test_user_state_and_ban_expiry`](tests/test_unit_storage.py#L71) |
| **Ошибка записи разблокировки**<br>Модульный тест | Домен остаётся заблокированным до успешного сохранения<br>[`test_domain_cache_changes_only_after_commit`](tests/test_unit_storage.py#L89) |
| **Запрос истории**<br>Модульный тест | Учтены пользователь, время, номер записи и страница<br>[`test_history_jobs_and_filters`](tests/test_unit_storage.py#L103) |
| **Обслуживание хранилища**<br>Модульный тест | Прерывания отмечены, очистка учитывает срок, пустые дни заполнены нулями<br>[`test_interrupted_jobs_purge_and_aggregate`](tests/test_unit_storage.py#L127) |
| **Событие ровно на нижней границе интервала**<br>Модульный тест | Запрос к базе исключает его из подсчёта<br>[`test_open_left_boundary_in_sql`](tests/test_unit_storage.py#L143) |
| **Первый запрос в 0 с, повтор в 58 с**<br>Модульный тест | Ждать 2 с, квота не расходуется<br>[`test_rate_rounds_up_even_at_zero_epoch`](tests/test_unit_storage.py#L162) |
| **Первый запрос в 0 с, повтор в 58,8 с**<br>Модульный тест | Остаток 1,2 с округлён вверх до 2 с<br>[`test_rate_rounds_up_even_at_zero_epoch`](tests/test_unit_storage.py#L162) |
| **Первый запрос в 1 с, повтор в 60,8 с**<br>Модульный тест | Остаток 0,2 с округлён вверх до 1 с<br>[`test_rate_rounds_up_even_at_zero_epoch`](tests/test_unit_storage.py#L162) |
| **Проверка минутной и суточной квот**<br>Модульный тест | Запрос учтён один раз, блокировка начинается с 10-го нарушения<br>[`test_two_windows_and_violation_boundary`](tests/test_unit_storage.py#L172) |
| **Обращение владельцу**<br>Модульный тест | Отдельное ограничение без расхода квоты загрузок<br>[`test_contact_is_separate_from_download_limits`](tests/test_unit_storage.py#L190) |

</details>

<a id="cases-test-unit-transport"></a>

### Сеть, повторы запросов и статусы

[`tests/test_unit_transport.py`](tests/test_unit_transport.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (22)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Сервер имён не вернул адресов**<br>Модульный тест | Соединение запрещено<br>[`test_dns_rejects_entire_mixed_answer`](tests/test_unit_transport.py#L59) |
| **Сервер имён вернул локальный адрес**<br>Модульный тест | Соединение запрещено<br>[`test_dns_rejects_entire_mixed_answer`](tests/test_unit_transport.py#L59) |
| **Вместе с публичным адресом получен частный**<br>Модульный тест | Отклонён весь ответ<br>[`test_dns_rejects_entire_mixed_answer`](tests/test_unit_transport.py#L59) |
| **Сервер имён вернул только публичный адрес**<br>Модульный тест | Разрешено соединение<br>[`test_dns_rejects_entire_mixed_answer`](tests/test_unit_transport.py#L59) |
| **4 байта без указанного размера при лимите 5**<br>Модульный тест | Файл сохранён целиком<br>[`test_download_compares_header_and_stream`](tests/test_unit_transport.py#L86) |
| **Заявлено и получено ровно 4 байта при лимите 4**<br>Модульный тест | Файл сохранён<br>[`test_download_compares_header_and_stream`](tests/test_unit_transport.py#L86) |
| **Заявлено 4 байта при лимите 3**<br>Модульный тест | Отказ по размеру источника (E-SIZE-SOURCE)<br>[`test_download_compares_header_and_stream`](tests/test_unit_transport.py#L86) |
| **Размер неизвестен, получено 4 байта при лимите 3**<br>Модульный тест | Чтение прервано (E-SIZE-SOURCE)<br>[`test_download_compares_header_and_stream`](tests/test_unit_transport.py#L86) |
| **Ответы 429 и 503**<br>Модульный тест | После одной повторной попытки загрузка прекращена (E-DL-FAIL)<br>[`test_retry_policy_and_json`](tests/test_unit_transport.py#L145) |
| **Файл не найден, код 404**<br>Модульный тест | Запрос не повторяется (E-DL-FAIL)<br>[`test_retry_policy_and_json`](tests/test_unit_transport.py#L145) |
| **Ответ источника содержит некорректный JSON**<br>Модульный тест | Данные отклонены (E-DL-FAIL)<br>[`test_retry_policy_and_json`](tests/test_unit_transport.py#L145) |
| **Ответ JSON больше 4 байт**<br>Модульный тест | Данные отклонены (E-DL-FAIL)<br>[`test_retry_policy_and_json`](tests/test_unit_transport.py#L145) |
| **Повторяется одно перенаправление**<br>Модульный тест | Запросы остановлены (E-DL-FAIL)<br>[`test_retry_policy_and_json`](tests/test_unit_transport.py#L145) |
| **Источник заблокирован**<br>Модульный тест | Отказ без повторов (E-URL-BLOCKED)<br>[`test_retry_policy_and_json`](tests/test_unit_transport.py#L145) |
| **Обнаружен внутренний адрес**<br>Модульный тест | Запрос отклонён без повтора (E-URL-INVALID)<br>[`test_retry_policy_and_json`](tests/test_unit_transport.py#L145) |
| **Первая попытка превысила время ожидания**<br>Модульный тест | Повтор успешно вернул данные<br>[`test_retry_policy_and_json`](tests/test_unit_transport.py#L145) |
| **Источник вернул «application/zip» вместо аудио**<br>Модульный тест | Отказ до записи на диск (E-FMT)<br>[`test_download_rejects_non_audio_before_writing`](tests/test_unit_transport.py#L158) |
| **Источник вернул «text/html; charset=utf-8» вместо аудио**<br>Модульный тест | Отказ до записи на диск (E-FMT)<br>[`test_download_rejects_non_audio_before_writing`](tests/test_unit_transport.py#L158) |
| **Telegram каждый раз просит подождать 6 с**<br>Модульный тест | После 5 пауз и 6 попыток повторы прекращены<br>[`test_telegram_retry_budget`](tests/test_unit_transport.py#L167) |
| **Несколько быстрых статусов**<br>Модульный тест | Отправлено одно итоговое изменение без кнопок<br>[`test_single_status_edit_coalesces_updates`](tests/test_unit_transport.py#L189) |
| **Telegram отклонил обновление статуса**<br>Модульный тест | Повторной правки и сбоя задания нет<br>[`test_single_status_edit_coalesces_updates`](tests/test_unit_transport.py#L189) |
| **Системная ошибка при обновлении статуса**<br>Модульный тест | Повторной правки и сбоя задания нет<br>[`test_single_status_edit_coalesces_updates`](tests/test_unit_transport.py#L189) |

</details>

<a id="cases-test-urlcheck"></a>

### Проверка ссылок и адресов

[`tests/test_urlcheck.py`](tests/test_urlcheck.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (42)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Несколько ссылок в тексте**<br>Модульный тест | Сохранён порядок, знаки препинания в конце удалены<br>[`test_extract_urls_strips_punctuation_and_keeps_order`](tests/test_urlcheck.py#L23) |
| **Текст без ссылок HTTP или HTTPS**<br>Модульный тест | Список ссылок пуст<br>[`test_extract_urls_none`](tests/test_urlcheck.py#L30) |
| **Публичный адрес IPv4 8.8.8.8**<br>Модульный тест | Доступ разрешён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Публичный адрес IPv6 2606:4700:4700::1111**<br>Модульный тест | Доступ разрешён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Адрес этого компьютера 127.0.0.1**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Частная сеть 10, адрес 10.1.2.3**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Частная сеть 172, адрес 172.16.0.1**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Локальная сеть, адрес 192.168.1.1**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Служебный адрес облака 169.254.169.254**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Внутренняя сеть провайдера 100.64.0.1**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Неопределённый адрес 0.0.0.0**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Адрес групповой рассылки 224.0.0.1**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Зарезервированный адрес 240.0.0.1**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Локальный IPv6 ::1**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Канальный адрес IPv6 fe80::1**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Частный IPv6 fc00::1**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Локальный IPv4 внутри IPv6 ::ffff:127.0.0.1**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Адрес 6to4 2002:7f00:1:: ведёт на этот компьютер**<br>Модульный тест | Доступ запрещён<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Вместо IP-адреса введено «not-an-ip»**<br>Модульный тест | Значение отклонено<br>[`test_is_public_ip`](tests/test_urlcheck.py#L113) |
| **Адрес начинается с ftp**<br>Модульный тест | Схема отклонена (E-URL-INVALID)<br>[`test_check_url_syntax_rejects`](tests/test_urlcheck.py#L179) |
| **Введена команда JavaScript вместо ссылки**<br>Модульный тест | Отказ (E-URL-INVALID)<br>[`test_check_url_syntax_rejects`](tests/test_urlcheck.py#L179) |
| **Адрес localhost**<br>Модульный тест | Обращение к этому компьютеру запрещено (E-URL-INVALID)<br>[`test_check_url_syntax_rejects`](tests/test_urlcheck.py#L179) |
| **Поддомен localhost**<br>Модульный тест | Обращение к этому компьютеру запрещено (E-URL-INVALID)<br>[`test_check_url_syntax_rejects`](tests/test_urlcheck.py#L179) |
| **Адрес 127.0.0.1**<br>Модульный тест | Обращение к этому компьютеру запрещено (E-URL-INVALID)<br>[`test_check_url_syntax_rejects`](tests/test_urlcheck.py#L179) |
| **Служебный адрес облачной сети**<br>Модульный тест | Обращение запрещено (E-URL-INVALID)<br>[`test_check_url_syntax_rejects`](tests/test_urlcheck.py#L179) |
| **Адрес ::1**<br>Модульный тест | Локальный IPv6 заблокирован (E-URL-INVALID)<br>[`test_check_url_syntax_rejects`](tests/test_urlcheck.py#L179) |
| **Адрес 10.0.0.1**<br>Модульный тест | Обращение в частную сеть запрещено (E-URL-INVALID)<br>[`test_check_url_syntax_rejects`](tests/test_urlcheck.py#L179) |
| **Порт 8080 вместо разрешённых 80 или 443**<br>Модульный тест | Ссылка отклонена (E-URL-INVALID)<br>[`test_check_url_syntax_rejects`](tests/test_urlcheck.py#L179) |
| **В ссылке переданы логин и пароль**<br>Модульный тест | Ссылка отклонена (E-URL-INVALID)<br>[`test_check_url_syntax_rejects`](tests/test_urlcheck.py#L179) |
| **Ссылка длиннее 2 048 символов**<br>Модульный тест | Отказ по длине (E-URL-INVALID)<br>[`test_check_url_syntax_rejects`](tests/test_urlcheck.py#L179) |
| **Обычные ссылки на портах 80 и 443**<br>Модульный тест | Синтаксис принят<br>[`test_check_url_syntax_accepts_standard_ports`](tests/test_urlcheck.py#L187) |
| **Домен в списке блокировок**<br>Модульный тест | Запрет распространяется на его поддомены<br>[`test_host_matches_subdomains`](tests/test_urlcheck.py#L195) |
| **Ссылка Spotify**<br>Модульный тест | Отказ для защищённого сервиса (E-SRC-PROTECTED)<br>[`test_streaming_services_are_protected`](tests/test_urlcheck.py#L228) |
| **Обычная ссылка YouTube**<br>Модульный тест | Отказ для защищённого сервиса (E-SRC-PROTECTED)<br>[`test_streaming_services_are_protected`](tests/test_urlcheck.py#L228) |
| **Ссылка Яндекс Музыки**<br>Модульный тест | Отказ для защищённого сервиса (E-SRC-PROTECTED)<br>[`test_streaming_services_are_protected`](tests/test_urlcheck.py#L228) |
| **Короткая ссылка YouTube**<br>Модульный тест | Отказ для защищённого сервиса (E-SRC-PROTECTED)<br>[`test_streaming_services_are_protected`](tests/test_urlcheck.py#L228) |
| **Прямая аудиоссылка на заблокированном домене**<br>Модульный тест | Срабатывает запрет домена<br>[`test_banned_domain_wins`](tests/test_urlcheck.py#L236) |
| **Неизвестный сайт**<br>Интеграционный тест | Отказ с указанием неподдерживаемого источника<br>[`test_unsupported_source`](tests/test_urlcheck.py#L244) |
| **Ссылки разных типов**<br>Интеграционный тест | Выбран подходящий обработчик источника<br>[`test_adapter_selection`](tests/test_urlcheck.py#L252) |
| **Исполнитель указан в начале названия**<br>Модульный тест | Повтор имени удалён<br>[`test_strip_artist_prefix`](tests/test_urlcheck.py#L263) |
| **Ввод для /ban_domain**<br>Модульный тест | Из ссылки выделено имя домена<br>[`test_normalize_domain`](tests/test_urlcheck.py#L275) |
| **Проверка корректной ссылки**<br>Интеграционный тест | Получен объект URL для дальнейшей обработки<br>[`test_url_object_type`](tests/test_urlcheck.py#L283) |

</details>

<a id="cases-test-wikimedia"></a>

### Wikimedia Commons

[`tests/test_wikimedia.py`](tests/test_wikimedia.py) · [К разделам](#contents)

<details>
<summary>Показать сценарии (13)</summary>

| Сценарий и тип теста | Ожидаемый результат и функция теста |
| --- | --- |
| **Страница файла Commons**<br>Модульный тест | Определено имя «Gymnopedie No. 1..ogg»<br>[`test_file_name_from_url`](tests/test_wikimedia.py#L98) |
| **Мобильная версия Commons**<br>Модульный тест | Определено имя «A b.flac»<br>[`test_file_name_from_url`](tests/test_wikimedia.py#L98) |
| **Страница файла в русской Википедии**<br>Модульный тест | Определено имя «Song.oga»<br>[`test_file_name_from_url`](tests/test_wikimedia.py#L98) |
| **Старая версия страницы Commons**<br>Модульный тест | Определено имя «Song.wav»<br>[`test_file_name_from_url`](tests/test_wikimedia.py#L98) |
| **Прямая ссылка на файл Commons**<br>Модульный тест | Определено имя «Gymnopedie No. 1..ogg»<br>[`test_file_name_from_url`](tests/test_wikimedia.py#L98) |
| **Ссылка на преобразованную копию**<br>Модульный тест | Определено исходное имя «Song.flac»<br>[`test_file_name_from_url`](tests/test_wikimedia.py#L98) |
| **Картинка на Commons**<br>Модульный тест | Исключена из аудиозаписей<br>[`test_not_commons_audio`](tests/test_wikimedia.py#L128) |
| **Главная страница Commons**<br>Модульный тест | Исключена из аудиозаписей<br>[`test_not_commons_audio`](tests/test_wikimedia.py#L128) |
| **Локальный файл Википедии**<br>Модульный тест | Исключён из записей Commons<br>[`test_not_commons_audio`](tests/test_wikimedia.py#L128) |
| **Статья Википедии**<br>Модульный тест | Исключена из аудиозаписей<br>[`test_not_commons_audio`](tests/test_wikimedia.py#L128) |
| **Ответ Wikimedia Commons**<br>Модульный тест | Прочитаны адрес файла, название, автор и лицензия<br>[`test_resolve_commons_file`](tests/test_wikimedia.py#L133) |
| **Файл отсутствует на Commons**<br>Модульный тест | Бот сообщает, что аудио не найдено<br>[`test_missing_file`](tests/test_wikimedia.py#L147) |
| **Ссылка Commons ведёт на видео**<br>Модульный тест | Файл отклонён как неподходящий для аудио<br>[`test_video_rejected`](tests/test_wikimedia.py#L154) |

</details>

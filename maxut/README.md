# DatsEscape bot

Python 3.11+. Игровой цикл использует стратегию из `../timur/`. Известные координаты выхода можно задать через `DATS_EXIT` в формате `x,y`. `DATS_CENTER_HINT` в том же формате задаёт ориентир для разведки до уточнения центра по текущим спавнам.

## Настройка и запуск

Установите зависимости: `python -m pip install -r requirements.txt`. Перед запуском задайте `TOKEN` в окружении; не помещайте его в исходники или коммиты. Для PowerShell: `$env:TOKEN = 'ваш-токен'`, затем `python -m bot.main` из каталога проекта.

Опциональные переменные окружения: `BASE_URL` (по умолчанию `http://games-test.datsteam.dev`; финальный сервер `http://games.datsteam.dev`), `LOGS_DIR` (по умолчанию `./game_logs`), `RUN_LABEL` (по умолчанию имя пользователя ОС), `REQUEST_TIMEOUT`, `MAX_CONSECUTIVE_ERRORS`, `SUMMARY_EVERY_TURNS`, `SERVER_LOGS_EVERY_TURNS`, `SAVE_RAW`.

Проверки: `python -m pytest`. Диагностика последнего раунда: `python tools/diagnose.py`; конкретной папки: `python tools/diagnose.py game_logs/<папка>`; всех: `python tools/diagnose.py --all`. После раунда вручную отправьте логи: `python tools/sync_logs.py`.

Все ручки настройки собраны в `bot/config.py`: `BASE_URL`, `REQUEST_TIMEOUT`, `MIN_REQUEST_INTERVAL`, `MAX_CONSECUTIVE_ERRORS`, `SUMMARY_EVERY_TURNS`, `SERVER_LOGS_EVERY_TURNS`, `SAVE_RAW`, `LOGS_DIR`, `RUN_LABEL`. Бот читает `nextTurnIn` в секундах, ограничивает частоту запросов до трёх в секунду и повторяет только GET-запросы. POST приказа не повторяется.

Маршруты API: `GET /api/arena`, `POST /api/move` (список команд передаётся в `mice`), `GET /api/logs`, `GET /api/rounds`. Каждая команда мыши использует `id`; поддерживаются `path`, `facing`, `heal`, `target`/`boost` и `recall` согласно документации игры.

## Папка логов

Каждый раунд получает отдельную папку в `game_logs/`. Формат каждого файла и каждого поля описан в [game_logs/README.md](game_logs/README.md). Папка логов специально не исключена из Git.

# Щибальки · запуск из dev/final-push

Код V4 находится в ветке dev/final-push начиная с 08fa8f8. Локальный тег final-candidate указывает на 3777013 и содержит раннюю версию без автозагрузки .env. Перед выбором версии сверить расписание с организаторами. План заморозки 19:30, финала 20:00 по Бишкеку. Слияние выполняет человек.

## Тренировка Improve-V5

Один оператор и один процесс с командным токеном. Запускать в новом окне PowerShell из корня проекта. TOKEN берётся из приватного maxut/.env или окружения. Значения в PowerShell имеют приоритет. В текущем локальном .env профиль V5 уже выставлен.

~~~powershell
Set-Location maxut
$env:BASE_URL='https://games-test.datsteam.dev'
$env:RUN_LABEL='Improve-V5'
python -c "from bot.environment import load_env; load_env(); from bot import config; print(config.RUN_LABEL, config.enabled_flags())"
python -m bot.main
~~~

Для воспроизведения на другой машине в maxut/.env выставить следующие значения. Переменные TOKEN и BASE_URL задаются отдельно.

~~~dotenv
DATS_SKIP_EMPTY_POST=1
DATS_GUARD_DASH=0
DATS_FACE_THREAT=1
DATS_NAV_KNOWN=1
DATS_EXIT_ZONE=1
DATS_CARRIER_GUARD=1
DATS_SOLO_CARRIER_PROBE=1
DATS_VISIBLE_ADVANCE=1
DATS_CARRIER_LOOP_GUARD=1
DATS_TRAP_MEMORY=1
DATS_SQUAD_COMBAT=1
DATS_FORMATION=1
DATS_SUPPLIES=1
DATS_RECONNECT=1
DATS_INTERCEPT=1
DATS_SCOUT_PROGRESS=1
~~~

Проверить 15 названий в summary.json → enabledFlags. Для возврата к V4 задать DATS_SCOUT_PROGRESS=0 и RUN_LABEL=Improve-V4. Для возврата к V3 выставить семь последних флагов в 0 и сменить RUN_LABEL. Завершать процесс перед переключением. Для сравнения использовать полные раунды. Проверять счёт после штрафов, убийства и потери, повторные люки, самую длинную паузу носильщика и первую сдачу. Согласованность атаки оценивать по попаданиям нескольких мышей по одной цели, а не только по запланированным рывкам.

## Финал

Выбор V3, V4 или V5 делает команда после тренировки. Перед стартом из maxut проверить python -m pytest и выбранный набор флагов. Сверить адрес и время у организаторов. После остановки тренировки в PowerShell установить адрес финала и метку выбранной версии.

~~~powershell
$env:BASE_URL='http://games.datsteam.dev'
$env:RUN_LABEL='shibalki-final-V5'
~~~

Для V3 или V4 заменить метку и применить настройки возврата выше. Запуск по сигналу организаторов из maxut командой python -m bot.main.

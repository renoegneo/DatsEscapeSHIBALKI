# Щибальки · запуск из dev/final-push

Код V7 находится в ветке dev/final-push начиная с 20670c5. Для V7 использовать final-candidate-v7. Локальный тег final-candidate указывает на 3777013 и содержит раннюю версию без автозагрузки .env. Перед выбором версии сверить расписание с организаторами. План заморозки 19:30, финала 20:00 по Бишкеку. Слияние выполняет человек.

## Тренировка Improve-V8

V8 включает DATS_FAST_SCOUT поверх профиля V7. Флаг по умолчанию выключен. Предел новых клеток за ход выбран для проверки: 6 при HP выше половины, до полной скорости с кепкой и HP выше 75%, 2 при HP 50% или ниже. Носильщик продолжает осторожную разведку. Скрытые ловушки на новых клетках повышают риск.

~~~powershell
Set-Location maxut
$env:BASE_URL='https://games-test.datsteam.dev'
$env:RUN_LABEL='Improve-V8'
$env:DATS_FAST_SCOUT='1'
python -c "from bot.environment import load_env; load_env(); from bot import config; print(config.RUN_LABEL, config.enabled_flags())"
python -m bot.main
~~~

Для полного профиля V8 ожидаются 22 флага. Сравнивать на полных тренировочных раундах ход первой сдачи, монеты и итоговый счёт, потери носильщиков и ловушки на 1000 клеток. После запуска проверить, что запись содержит Improve-V8 и DATS_FAST_SCOUT. Возврат к V7 через DATS_FAST_SCOUT=0 и RUN_LABEL=Improve-V7.

## Тренировка Improve-V7

Один оператор и один процесс с командным токеном. Запускать в новом окне PowerShell из корня проекта. TOKEN берётся из приватного maxut/.env или окружения. Значения в PowerShell имеют приоритет. В текущем локальном .env профиль V7 уже выставлен.

~~~powershell
Set-Location maxut
$env:BASE_URL='https://games-test.datsteam.dev'
$env:RUN_LABEL='Improve-V7'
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
DATS_CARRIER_FRONTIER=1
DATS_SPAWN_EXIT=1
DATS_STALLED_RECALL=1
DATS_DEFEND_ROUTE=1
DATS_STAY_INWARD=1
DATS_BALANCE_8_11=1
~~~

Проверить 21 название в summary.json → enabledFlags. DATS_STAY_INWARD сохраняет общий проход и удерживает отряд от возврата к кольцу. DATS_BALANCE_8_11 включает новый расчёт дальности рывка и угроз. Для V6 выключить оба новых флага и задать RUN_LABEL=Improve-V6.

В V7 DATS_DEFEND_ROUTE имеет приоритет над DATS_INTERCEPT. Для сравнения с прежним боем выставить DATS_DEFEND_ROUTE=0 и RUN_LABEL=Improve-V7-combat-control. Для возврата к V5 выключить шесть последних флага и поставить RUN_LABEL=Improve-V5. После отката на V5 для возврата к V4 задать DATS_SCOUT_PROGRESS=0 и RUN_LABEL=Improve-V4. Для возврата к V3 выставить тринадцать последних флагов в 0 и сменить RUN_LABEL. Завершать процесс перед переключением. Для сравнения использовать полные раунды. Проверять счёт после штрафов, убийства и потери, повторные люки, самую длинную паузу носильщика и первую сдачу. Согласованность атаки оценивать по попаданиям нескольких мышей по одной цели, а не только по запланированным рывкам.

На тренировке сверить число выживших и расстояние до центра через 20 ходов после каждого спавна. Считать реальные попадания, потери носильщиков, первый ход эвакуации, сданные монеты и итоговый счёт. Отзыв разрешён при 1–2 мышах без груза вдали от центра после 25 ходов без прогресса. Проверить ответ сервера на recall и время нового спавна.

## Финал

Выбор V3, V4, V5, V6 или V7 делает команда после тренировки. Перед стартом из maxut проверить python -m pytest и выбранный набор флагов. Сверить адрес и время у организаторов. После остановки тренировки в PowerShell установить адрес финала и метку выбранной версии.

~~~powershell
$env:BASE_URL='http://games.datsteam.dev'
$env:RUN_LABEL='shibalki-final-V7'
~~~

Для V3, V4, V5 или V6 заменить метку и применить настройки возврата выше. Запуск по сигналу организаторов из maxut командой python -m bot.main.

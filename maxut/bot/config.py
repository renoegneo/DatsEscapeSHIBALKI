"""Настройки бота. Значения можно менять здесь или через переменные среды."""
import os
import getpass

# Ручка настройки: адреса серверов; по умолчанию используем тестовый сервер.
BASE_URL = os.getenv("BASE_URL", "http://games-test.datsteam.dev").rstrip("/")
# Ручка настройки: таймаут одного HTTP-запроса, секунды.
REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "5"))
# Ручка настройки: максимум времени между началом запросов (не чаще 3/сек).
MIN_REQUEST_INTERVAL = 1 / 3
# Ручка настройки: число ошибок подряд до остановки цикла.
MAX_CONSECUTIVE_ERRORS = int(os.getenv("MAX_CONSECUTIVE_ERRORS", "5"))
# Ручка настройки: раз в сколько ходов сохранять сводку и читать серверные логи.
SUMMARY_EVERY_TURNS = int(os.getenv("SUMMARY_EVERY_TURNS", "20"))
SERVER_LOGS_EVERY_TURNS = int(os.getenv("SERVER_LOGS_EVERY_TURNS", "5"))
# Ручка настройки: писать ли полные ответы arena в raw.jsonl.gz.
SAVE_RAW = os.getenv("SAVE_RAW", "true").lower() not in {"0", "false", "no"}
LOGS_DIR = os.getenv("LOGS_DIR", "game_logs")
RUN_LABEL = os.getenv("RUN_LABEL", getpass.getuser())



def feature_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


FEATURE_FLAGS = (
    # Ручка настройки: вести одиночного носильщика к границе обзора, разрешая выход из тупика.
    "DATS_CARRIER_FRONTIER",
    # Ручка настройки: удерживать цель разведки и избегать повторного прохода назад.
    "DATS_SCOUT_PROGRESS",
    # Ручка настройки: подходить к видимым противникам у края по проверенному пути с поддержкой.
    "DATS_INTERCEPT",
    # Ручка настройки: проверить путь к отрезанному носильщику силами одной свободной мыши.
    "DATS_RECONNECT",
    # Ручка настройки: согласовать сбор сыра, снаряжения и близких мешков с лечением.
    "DATS_SUPPLIES",
    # Ручка настройки: двигаться группами, прикрывать союзников и отступать при перезарядке.
    "DATS_FORMATION",
    # Ручка настройки: разрешать согласованные атаки с разных сторон независимо от роли.
    "DATS_SQUAD_COMBAT",
    # Ручка настройки: учитывать люки и входы телепортов из результатов движения.
    "DATS_TRAP_MEMORY",
    # Ручка настройки: выводить носильщика из повторяющихся остановок, пока жив отряд.
    "DATS_CARRIER_LOOP_GUARD",
    # Ручка настройки: предпочитать видимый путь к центру слепому повороту сборщика.
    "DATS_VISIBLE_ADVANCE",
    # Ручка настройки: разрешить одиночному носильщику осторожную разведку.
    "DATS_SOLO_CARRIER_PROBE",
    # Ручка настройки: подбор защиты на проверенном пути и один помощник при угрозе.
    "DATS_CARRIER_GUARD",
    # Ручка настройки: останавливаться на свободной клетке центральной зоны 5x5.
    "DATS_EXIT_ZONE",
    # Ручка настройки: пропускать пустой POST и писать причину ожидания в лог.
    "DATS_SKIP_EMPTY_POST",
    # Ручка настройки: проверенные клетки атаки и свободная клетка остановки рывка.
    "DATS_GUARD_DASH",
    # Ручка настройки: поворачиваться к лично видимой угрозе с готовым рывком.
    "DATS_FACE_THREAT",
    # Ручка настройки: искать проход по известной карте и предпочитать длиннее проверенный префикс.
    "DATS_NAV_KNOWN",
)


def enabled_flags() -> tuple[str, ...]:
    return tuple(name for name in FEATURE_FLAGS if feature_flag(name))

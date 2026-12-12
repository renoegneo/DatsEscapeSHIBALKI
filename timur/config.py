import os

# Базовый URL сервера:
# Тест: https://games-test.datsteam.dev (или http://games-test.datsteam.dev)
# Прод: https://games.datsteam.dev (или http://games.datsteam.dev)
BASE_URL = os.getenv("DATS_URL", "https://games-test.datsteam.dev").rstrip("/")

# Токен команды из личного кабинета
TOKEN = os.getenv("DATS_TOKEN", "YOUR_TOKEN_HERE")

# Параметры игры
TOTAL_TURNS = 900
BASE_COINS_CAP = 5
BASE_CHEESE_CAP = 2
BELT_BONUS = 2

DASH_RANGE = 8
DASH_BOOST_RANGE = 11


def arena_speed(mouse: dict) -> int:
    # API speed already includes boots.
    return mouse.get("speed", 8 + 2 * bool(mouse.get("equipment", {}).get("boots")))


def dash_limit(mouse: dict, boost=False) -> int:
    return 11 + max(0, arena_speed(mouse) - 8) + (3 if boost else 0)


# Если известны точные координаты центра (выхода) в текущем раунде,
# можно задать их через переменную окружения, например: "500,500"
def read_position(name: str) -> tuple[int, int] | None:
    value = os.getenv(name)
    if not value:
        return None
    x, y = value.split(",")
    return int(x), int(y)


EXIT_OVERRIDE = read_position("DATS_EXIT")
CENTER_HINT = read_position("DATS_CENTER_HINT")

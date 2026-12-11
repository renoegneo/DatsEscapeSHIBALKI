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

# Если известны точные координаты центра (выхода) в текущем раунде,
# можно задать их через переменную окружения, например: "500,500"
_exit_env = os.getenv("DATS_EXIT", "")
EXIT_OVERRIDE: tuple[int, int] | None = (
    tuple(map(int, _exit_env.split(","))) if "," in _exit_env else None
)

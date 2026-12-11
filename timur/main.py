import logging
import os
import time
from datetime import datetime
from api_client import GameClient
from config import BASE_URL, TOKEN
from strategy import BotStrategy
from world_state import WorldMemory


def setup_logger() -> logging.Logger:
    os.makedirs("logs", exist_ok=True)
    log_path = os.path.join("logs", f"bot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")

    logger = logging.getLogger("datsescape")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter("%(asctime)s | %(message)s", datefmt="%H:%M:%S")

    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    logger.info("Логи сохраняются в %s", log_path)
    return logger


def main() -> None:
    logger = setup_logger()

    if TOKEN == "YOUR_TOKEN_HERE" or not TOKEN:
        logger.error("Укажите токен в config.py или в переменной окружения DATS_TOKEN!")
        return

    client = GameClient(BASE_URL, TOKEN)
    memory = WorldMemory()
    strategy = BotStrategy(memory)

    last_turn = -1
    last_round = None

    logger.info("Бот запущен. Сервер: %s", BASE_URL)

    try:
        while True:
            try:
                t_start = time.monotonic()
                arena = client.get_arena()

                if "_error" in arena:
                    logger.warning("[GET /arena 400] %s", arena["_error"])
                    time.sleep(1.0)
                    continue

                round_id = arena.get("roundId")
                turn_no = arena.get("turnNo", 0)
                next_turn_in = float(arena.get("nextTurnIn", 1.0))

                # Если ход ещё не сменился — ждём до начала следующего хода (лимит 3 req/s!)
                if round_id == last_round and turn_no == last_turn:
                    wait_s = max(0.35, min(next_turn_in + 0.03, 1.5))
                    time.sleep(wait_s)
                    continue

                last_round = round_id
                last_turn = turn_no

                mice = arena.get("mice", [])
                enemies = arena.get("enemy", [])

                if not mice:
                    logger.info("[Ход %s] Отряд на переспавне, ждём...", turn_no)
                    time.sleep(max(0.5, min(next_turn_in + 0.05, 1.5)))
                    continue

                move_payload = strategy.decide_turn(arena)
                res = client.post_move(move_payload)

                elapsed_ms = (time.monotonic() - t_start) * 1000
                total_coins = sum(m.get("pocket", {}).get("coins", 0) for m in mice)

                if "_error" in res:
                    logger.warning("[Ход %s] Ошибка POST /move: %s", turn_no, res["_error"])
                else:
                    logger.info(
                        "[Раунд %s | Ход %s] Мышей: %d | Монет в карманах: %d | "
                        "Врагов видно: %d | Команд: %d | %.0f мс",
                        round_id,
                        turn_no,
                        len(mice),
                        total_coins,
                        len(enemies),
                        len(move_payload["mice"]),
                        elapsed_ms,
                    )

                # Ждём до следующего хода, чтобы не спамить API (> 3 req/s)
                sleep_for = max(0.35, next_turn_in + 0.03)
                time.sleep(min(sleep_for, 1.8))

            except Exception as exc:
                logger.exception("[Исключение] %s", exc)
                time.sleep(0.6)
    except KeyboardInterrupt:
        logger.info("Остановка бота пользователем.")


if __name__ == "__main__":
    main()

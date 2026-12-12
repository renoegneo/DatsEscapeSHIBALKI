"""Игровой цикл со стратегией Тимура и журналами Максима."""
import json
import logging
import time
import traceback
from collections import Counter

if __name__ == "__main__":
    from .environment import load_env

    load_env()

from . import config
from .api import GameAPI
from .decide import WorldMemory, decide
from .logger_setup import RoundLogger
from .validate import validate_orders


def value(data, *keys, default=None):
    for key in keys:
        if key in data:
            return data[key]
    return default


def arena_mice(arena):
    return value(arena, "mice", default=[])


def run():
    from urllib.parse import urlsplit
    endpoint = urlsplit(config.BASE_URL)
    if endpoint.scheme not in {"http", "https"} or not endpoint.hostname or "\\" in config.BASE_URL:
        raise ValueError("Некорректный BASE_URL. Используйте https://games-test.datsteam.dev без обратного слеша")
    print(f"Запуск бота · профиль {config.RUN_LABEL} · флагов {len(config.enabled_flags())}", flush=True)
    api = GameAPI()
    print("Подключение к арене…", flush=True)
    memory = WorldMemory()
    logger = None
    errors_in_row = 0
    played = skipped = invalid_count = 0
    latencies = []
    deaths = []
    death_ids = set()
    last_turn = None
    last_state = None
    previous_orders = []
    previous_round = None
    reason_counts = Counter()

    def summary():
        if not logger:
            return
        payload = {"schema": 1, "roundId": previous_round, "turnsPlayed": played,
                   "enabledFlags": list(config.enabled_flags()),
                   "errorsByType": dict(logger.error_counts), "invalidOrders": invalid_count,
                   "truncatedByReason": dict(reason_counts), "mouseDeaths": deaths,
                   "requestLatencyMsAverage": round(sum(latencies) / len(latencies), 2) if latencies else 0,
                   "requestLatencyMsMax": round(max(latencies), 2) if latencies else 0,
                   "skippedTurns": skipped}
        summary_path = logger.directory / "summary.json"
        from .logger_setup import scrub
        with summary_path.open("w", encoding="utf-8") as summary_file:
            summary_file.write(scrub(json.dumps(payload, ensure_ascii=False, indent=2)) + "\n")
            summary_file.flush()

    def read_server_logs():
        events = api.get_logs()
        memory.observe_server_logs(events)
        logger.write_server_logs(events)

    try:
        while True:
            started = time.monotonic()
            arena = None
            turn_no = None
            received_ms = 0
            try:
                arena = api.get_arena()
                last_state = arena
                received_ms = round((time.monotonic() - started) * 1000, 2)
                round_id = value(arena, "roundId", "roundID")
                turn_no = value(arena, "turnNo", "turn", default=0)
                if logger is None or round_id != previous_round:
                    if logger:
                        summary()
                        logger.close()
                    previous_round = round_id
                    last_turn = None
                    previous_orders = []
                    played = skipped = invalid_count = 0
                    latencies = []
                    deaths = []
                    death_ids = set()
                    reason_counts = Counter()
                    errors_in_row = 0
                    logger = RoundLogger(round_id, "games-test" in config.BASE_URL)
                    logger.info(f"Начат раунд {round_id}", turn_no)
                mice = arena_mice(arena)
                for mouse in mice:
                    mid = mouse.get("id")
                    hp = mouse.get("hp")
                    if mid not in death_ids and hp is not None and hp <= 0:
                        deaths.append({"id": mid, "turnNo": turn_no})
                        death_ids.add(mid)
                if last_turn is not None and turn_no > last_turn + 1:
                    skipped += turn_no - last_turn - 1
                    logger.warning(f"Пропущены ходы: {last_turn} -> {turn_no}", turn_no)
                if last_turn == turn_no:
                    time.sleep(max(0.05, float(value(arena, "nextTurnIn", default=0.25))))
                    continue
                logger.write_raw(arena)
                if previous_orders:
                    moves = value(arena, "moves", default=[])
                    matched_ids = set()
                    for move in moves:
                        mouse_id = move.get("mouseId")
                        if any(value(order, "id", "mouseId") == mouse_id for order in previous_orders):
                            matched_ids.add(mouse_id)
                            diff = {"turnNo": turn_no, "mouseId": mouse_id,
                                    "requested": move.get("requested"),
                                    "command": next(o for o in previous_orders if value(o, "id", "mouseId") == mouse_id),
                                    "steps": move.get("steps"), "completed": move.get("completed"),
                                    "reason": move.get("reason"), "position": move.get("position")}
                            logger.write_move_diff(diff)
                            if move.get("reason"):
                                reason_counts[move["reason"]] += 1
                    for order in previous_orders:
                        mouse_id = value(order, "id", "mouseId")
                        if mouse_id not in matched_ids:
                            logger.write_move_diff({"turnNo": turn_no, "mouseId": mouse_id,
                                                    "requested": None, "command": order, "steps": None, "completed": False,
                                                    "reason": "missing_from_moves", "position": None})
                            reason_counts["missing_from_moves"] += 1
                skip_empty_posts = config.feature_flag("DATS_SKIP_EMPTY_POST")
                trace = {} if skip_empty_posts else None
                orders = decide({**arena, "roundId": round_id, "turnNo": turn_no}, memory, trace=trace)
                good, bad = validate_orders(
                    orders, mice, value(arena, "enemy", default=[]),
                    y_up_sign=memory.y_up_sign,
                )
                memory.remember_paths(turn_no, good)
                invalid_count += len(bad)
                for order, why in bad:
                    logger.write_error({"type": "InvalidOrder", "message": why, "turnNo": turn_no, "order": order, "lastOrders": previous_orders})
                    logger.warning(f"Невалидный приказ пропущен: {why}", turn_no)
                move_started = time.monotonic()
                try:
                    if skip_empty_posts and not good:
                        if not mice:
                            reasons = "no_live_mice"
                        elif orders:
                            reasons = "all_orders_invalid"
                        else:
                            counts = Counter(decision["reason"] for decision in trace.values() if decision["reason"])
                            reasons = ", ".join(f"{reason}={count}" for reason, count in sorted(counts.items()))
                        logger.info(f"Пустой ход без POST: {reasons or 'no_orders'}", turn_no)
                        response = None
                    else:
                        response = api.post_move(round_id, turn_no, good)
                except Exception as move_error:
                    logger.warning(f"Ответ на отправку хода с ошибкой: {type(move_error).__name__}: {move_error}", turn_no)
                    # POST не повторяем даже при таймауте: сервер мог принять ход.
                    failed_response = getattr(move_error, "response", None)
                    failed_status = failed_response.status_code if failed_response is not None else None
                    try:
                        failed_body = failed_response.json() if failed_response is not None else None
                    except ValueError:
                        failed_body = failed_response.text if failed_response is not None else None
                    move_ms = round((time.monotonic() - move_started) * 1000, 2)
                    latencies.extend([received_ms, move_ms])
                    played += 1
                    logger.write_error({"type": type(move_error).__name__, "message": str(move_error),
                                        "traceback": traceback.format_exc(), "turnNo": turn_no,
                                        "httpStatus": failed_status, "response": failed_body,
                                        "lastOrders": good, "state": arena})
                    if played % config.SERVER_LOGS_EVERY_TURNS == 0:
                        try:
                            read_server_logs()
                        except Exception as exc:
                            logger.write_error({"type": type(exc).__name__, "message": str(exc), "traceback": traceback.format_exc(), "turnNo": turn_no, "lastOrders": good})
                    logger.write_turn({"schema": 1, "roundId": round_id, "turnNo": turn_no,
                                       "arenaResponseMs": received_ms, "moveResponseMs": move_ms,
                                       "requests": api.reset_turn_count(),
                                       "mice": [{"id": m.get("id"), "position": m.get("position"), "hp": m.get("hp"), "pocket": m.get("pocket")} for m in mice],
                                       "orders": good, "roles": {"scout": memory.scout_id, "carrier": memory.carrier_id},
                                       "confirmedExit": memory.confirmed_exit, "moveHttpStatus": failed_status, "moveResponse": failed_body})
                    previous_orders = good
                    last_turn = turn_no
                    errors_in_row += 1
                    if played % config.SUMMARY_EVERY_TURNS == 0:
                        summary()
                    if errors_in_row >= config.MAX_CONSECUTIVE_ERRORS:
                        break
                    time.sleep(max(0, float(value(arena, "nextTurnIn", default=0.25))))
                    continue
                move_ms = round((time.monotonic() - move_started) * 1000, 2)
                latencies.extend([received_ms, move_ms])
                played += 1
                if played % config.SERVER_LOGS_EVERY_TURNS == 0:
                    try:
                        read_server_logs()
                    except Exception as exc:
                        logger.write_error({"type": type(exc).__name__, "message": str(exc), "traceback": traceback.format_exc(), "turnNo": turn_no, "lastOrders": previous_orders})
                logger.write_turn({"schema": 1, "roundId": round_id, "turnNo": turn_no,
                                   "arenaResponseMs": received_ms, "moveResponseMs": move_ms,
                                   "requests": api.reset_turn_count(),
                                   "mice": [{"id": m.get("id"), "position": m.get("position"), "hp": m.get("hp"), "pocket": m.get("pocket")} for m in mice],
                                   "orders": good, "roles": {"scout": memory.scout_id, "carrier": memory.carrier_id},
                                       "confirmedExit": memory.confirmed_exit,
                                   "moveHttpStatus": response.status_code if response is not None else None,
                                   "moveResponse": response.json() if hasattr(response, "json") else response})
                previous_orders = good
                last_turn = turn_no
                errors_in_row = 0
                if played % config.SUMMARY_EVERY_TURNS == 0:
                    summary()
                time.sleep(max(0, float(value(arena, "nextTurnIn", default=0.25))))
            except Exception as exc:
                errors_in_row += 1
                if logger:
                    error_turn = turn_no if turn_no is not None else last_turn
                    logger.write_error({"type": type(exc).__name__, "message": str(exc), "traceback": traceback.format_exc(), "turnNo": error_turn, "lastOrders": previous_orders, "state": arena or last_state})
                    logger.error(f"Ошибка цикла: {type(exc).__name__}: {exc}", error_turn)
                    if arena is not None and turn_no is not None and turn_no != last_turn:
                        played += 1
                        logger.write_turn({"schema": 1, "roundId": previous_round, "turnNo": turn_no,
                                           "arenaResponseMs": received_ms, "moveResponseMs": None,
                                           "requests": api.reset_turn_count(),
                                           "mice": [{"id": m.get("id"), "position": m.get("position"), "hp": m.get("hp"), "pocket": m.get("pocket")} for m in arena_mice(arena)],
                                           "orders": [], "moveHttpStatus": None, "moveResponse": None})
                        last_turn = turn_no
                        if played % config.SUMMARY_EVERY_TURNS == 0:
                            summary()
                if logger is None:
                    # Connection failures can occur before a round logger exists.
                    from .logger_setup import scrub
                    print(scrub(f"Ошибка подключения {errors_in_row}/{config.MAX_CONSECUTIVE_ERRORS}: "
                                f"{type(exc).__name__}: {exc}"), flush=True)
                if errors_in_row >= config.MAX_CONSECUTIVE_ERRORS:
                    if logger is None:
                        print("Бот остановлен после ошибок подключения. Проверьте BASE_URL и доступность сервера.", flush=True)
                    break
                wait_seconds = float(value(arena, "nextTurnIn", default=0.5)) if arena else 0.5
                time.sleep(max(0.05, wait_seconds))
    except KeyboardInterrupt:
        if logger:
            logger.info("Остановка по Ctrl+C", last_turn)
    finally:
        summary()
        if logger:
            logger.close()


if __name__ == "__main__":
    run()

from bot.decide import WorldMemory
from timur.strategy import BotStrategy


def test_server_hatch_is_shared_even_when_mouse_died():
    memory = WorldMemory()
    bot = BotStrategy(memory, flags={"DATS_TRAP_MEMORY"})
    bot.decide_turn({"turnNo": 14, "roundId": "r", "moves": [
        {"mouseId": "lost", "reason": "trap", "position": [44, 343], "alive": False}
    ]})
    assert not memory.is_trap_dangerous((44, 343), 18)
    assert memory.is_trap_dangerous((44, 343), 19)
    result = bot.decide_turn({"turnNo": 19, "roundId": "r", "cells": [[44, 342], [44, 343]],
                              "coins": [[44, 343]], "mice": [
        {"id": "other", "position": [44, 342], "facing": "down", "speed": 5}
    ]})
    assert all([44, 343] not in o.get("path", []) for o in result["mice"])
    bot.decide_turn({"turnNo": 1, "roundId": "new"})
    assert not memory.traps_reactivate_at


def test_teleport_blocks_only_confirmed_entry():
    memory = WorldMemory()
    memory.update({"roundId": "r", "turnNo": 1, "mice": [{"id": "m", "position": [0, 0]}]})
    memory.remember_paths(1, [{"id": "m", "path": [[1, 0], [2, 0], [3, 0]]}])
    memory.update({"roundId": "r", "turnNo": 2, "moves": [
        {"mouseId": "m", "reason": "teleport", "requested": 3, "steps": 2, "position": [8, 7]}
    ]}, track_traps=True)
    assert memory.traps_reactivate_at == {(2, 0): 7}

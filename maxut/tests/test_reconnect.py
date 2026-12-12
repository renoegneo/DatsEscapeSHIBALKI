from timur.strategy import BotStrategy
from timur.world_state import WorldMemory


def test_reconnect_after_teleport_until_carrier_can_follow():
    memory = WorldMemory()
    bot = BotStrategy(memory, flags={"DATS_RECONNECT", "DATS_FORMATION", "DATS_EXIT_ZONE"})
    mice = [{"id": "laden", "position": [2, 2], "hp": 25, "speed": 5, "facing": "right",
             "pocket": {"coins": 5}},
            {"id": "scout", "position": [6, 2], "speed": 5, "facing": "left"}]
    arena = {"roundId": "r", "size": [101, 5], "mice": mice,
             "cells": [[i, 2] for i in range(2, 7)]}
    for turn, x in enumerate([5, 4, 3], 1):
        trace = {}
        orders = bot.decide_turn(dict(arena, turnNo=turn), trace=trace)["mice"]
        assert trace["scout"]["branch"] == "reconnect"
        assert orders == [{"id": "scout", "path": [[x, 2]]}]
        mice[1]["position"] = [x, 2]
    orders = bot.decide_turn(dict(arena, turnNo=4))["mice"]
    path = next(o["path"] for o in orders if o["id"] == "laden")
    assert path[0] == [3, 2]
    assert all(tuple(p) in memory.visited_positions for p in path)

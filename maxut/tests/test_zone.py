from bot.decide import WorldMemory
from timur.strategy import BotStrategy


def test_round_size_cache():
    memory = WorldMemory()
    for size in ([823, 805], None, [True, 8], [9]):
        memory.update({"roundId": "r", "size": size})
        assert memory.arena_center == (411, 402)
        assert memory.confirmed_exit is None
    memory.update({"roundId": "next"})
    assert memory.arena_center is None


def test_distinct_zone_stops_with_wall_and_occupied_cell():
    memory = WorldMemory()
    memory.reset("r")
    memory.visited_positions.update((x, y) for x in range(405, 409) for y in range(408, 415))
    mice = [{"id": str(y), "position": [x, y], "facing": "right",
             "speed": 5, "pocket": {"coins": 1}}
            for x, y in [(407, 410), (406, 411), (409, 412)]]
    state = {"roundId": "r", "turnNo": 5, "size": [823, 823], "mice": mice,
             "walls": [[409, 411]], "cells": list(memory.visited_positions)}
    orders = BotStrategy(memory, flags={"DATS_EXIT_ZONE"}).decide_turn(state)["mice"]
    paths = [o["path"] for o in orders if "path" in o]
    ends = {tuple(p[-1]) for p in paths}
    assert len(ends) == len(paths) == 2
    assert not ends & {(409, 411), (409, 412)}
    assert all(409 <= v <= 413 for end in ends for v in end)
    assert all(tuple(c) in memory.visited_positions for p in paths for c in p[:-1])
    assert {"id": "412", "facing": "right"} in orders

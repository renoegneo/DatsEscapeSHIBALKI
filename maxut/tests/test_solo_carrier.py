from bot.decide import WorldMemory
from timur.strategy import BotStrategy


def test_solo_carrier_probes_one_cell_when_stranded():
    state = {"roundId": "r", "turnNo": 1, "size": [823, 823],
             "cells": [[399, 135], [399, 136], [399, 137]],
             "walls": [[398, 135], [400, 135], [399, 134]],
             "mice": [{"id": "m", "position": [399, 135], "facing": "down",
                       "pocket": {"coins": 1}}]}
    assert BotStrategy(WorldMemory()).decide_turn(state)["mice"] == []
    trace = {}
    result = BotStrategy(WorldMemory(), flags={"DATS_SOLO_CARRIER_PROBE"}).decide_turn(state, trace=trace)
    assert result["mice"] == [{"id": "m", "path": [[399, 136]]}]
    assert trace["m"]["branch"] == "solo_carrier_probe"


def test_solo_carrier_prefers_verified_progress():
    memory = WorldMemory()
    memory.reset("r")
    memory.visited_positions.update({(0, 1), (0, 2), (1, 2)})
    state = {"roundId": "r", "turnNo": 1, "size": [823, 823],
             "cells": [[0, 0], [0, 1], [0, 2], [1, 2], [1, 0]],
             "mice": [{"id": "m", "position": [0, 0], "facing": "down",
                       "pocket": {"coins": 1}}]}
    trace = {}
    result = BotStrategy(memory, flags={"DATS_EXIT_ZONE", "DATS_SOLO_CARRIER_PROBE"}).decide_turn(state, trace=trace)
    assert result["mice"][0]["path"] == [[0, 1], [0, 2], [1, 2]]
    assert trace["m"]["branch"] == "verified_carrier"



def test_solo_carrier_breaks_repeated_stops_and_keeps_checked_corridor():
    from collections import deque

    memory = WorldMemory()
    memory.reset("r")
    memory.visited_positions.update((x, 0) for x in range(12))
    memory.spawn_based_center = (100, 0)
    memory.recent_positions["m"] = deque([(10, 0), (5, 0), (10, 0)], maxlen=10)
    state = {"roundId": "r", "turnNo": 10, "cells": list(memory.visited_positions),
             "walls": [],
             "mice": [{"id": "m", "position": [5, 0], "speed": 5, "facing": "left",
                       "pocket": {"coins": 1}}]}
    trace = {}
    bot = BotStrategy(memory, flags={"DATS_SOLO_CARRIER_PROBE"})
    order = bot.decide_turn(state, trace=trace)["mice"][0]
    assert order["path"][-1] not in [[10, 0], [5, 0]]
    assert trace["m"]["branch"] == "solo_carrier_probe"
    assert memory.repeated_stops("m", 11) == {(10, 0), (5, 0)}
    memory.recent_positions["m"].append(tuple(order["path"][-1]))
    assert memory.repeated_stops("m", 20) == set()

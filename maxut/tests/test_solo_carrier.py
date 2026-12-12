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

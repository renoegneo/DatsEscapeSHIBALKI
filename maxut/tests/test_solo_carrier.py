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



def test_carrier_with_living_scout_uses_verified_escape_from_cycle():
    from collections import deque

    def run(flags):
        memory = WorldMemory()
        memory.reset("r")
        memory.visited_positions.update((x, 0) for x in range(12))
        memory.visited_positions.update({(5, 1), (5, 2), (6, 2), (7, 2)})
        memory.spawn_based_center = (100, 0)
        memory.recent_positions["m"] = deque([(10, 0), (5, 0), (10, 0)], maxlen=10)
        state = {"roundId": "r", "turnNo": 10, "cells": list(memory.visited_positions),
                 "mice": [{"id": "m", "position": [5, 0], "speed": 5, "facing": "right",
                           "pocket": {"coins": 1}},
                          {"id": "scout", "position": [60, 60], "speed": 5, "facing": "right"}]}
        trace = {}
        orders = BotStrategy(memory, flags=flags).decide_turn(state, trace=trace)["mice"]
        path = next(o["path"] for o in orders if o["id"] == "m")
        assert all(tuple(point) in memory.visited_positions for point in path)
        return path[-1], trace["m"]["branch"]

    assert run(set()) == ([10, 0], "verified_carrier")
    stop, branch = run({"DATS_CARRIER_LOOP_GUARD"})
    assert stop not in [[5, 0], [10, 0]]
    assert branch == "carrier_loop_detour"

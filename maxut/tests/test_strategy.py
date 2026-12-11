from bot.decide import WorldMemory, decide
from timur.strategy import bfs_path


def test_full_load_keeps_moving_at_estimated_center():
    state = {
        "roundId": "test", "turnNo": 1, "cells": [[0, 0]],
        "mice": [
            {"id": "m", "position": [0, 0], "speed": 5, "facing": "right",
             "pocket": {"coins": 5}},
        ],
    }
    orders = decide(state, WorldMemory())
    assert orders[0]["path"]


def test_full_load_explores_inward_when_exit_is_far():
    memory = WorldMemory()
    state = {
        "roundId": "test", "turnNo": 2, "cells": [[0, 0], [1, 0], [-1, 0]],
        "cheese": [[-1, 0]],
        "mice": [
            {"id": "m", "position": [0, 0], "speed": 5, "facing": "right",
             "pocket": {"coins": 5}},
        ],
    }
    memory.reset("test")
    memory.spawn_based_center = (450, 0)
    orders = decide(state, memory)
    assert orders[0]["path"][-1][0] > 0


def test_collision_changes_destination_without_marking_a_spawn_entry():
    memory = WorldMemory()
    memory.update({"roundId": "test", "turnNo": 1, "mice": [{"id": "m", "position": [0, 0]}]})
    memory.remember_paths(1, [{"id": "m", "path": [[1, 0]]}])
    state = {
        "roundId": "test", "turnNo": 2, "cells": [[0, 0], [1, 0], [0, 1]],
        "coins": [[1, 0], [0, 1]],
        "mice": [{"id": "m", "position": [0, 0], "speed": 5, "facing": "right"}],
        "moves": [{
            "mouseId": "m", "steps": 0, "requested": 1, "position": [0, 0], "reason": "collision",
        }],
    }
    assert decide(state, memory) == [{"id": "m", "path": [[0, 1]]}]
    assert ((0, 0), (1, 0)) not in memory.blocked_spawn_entries
    assert bfs_path(
        (0, 0), {(2, 0)}, memory, set(), 2, max_dist=2, danger_steps=2, avoid_stop=(1, 0),
    ) == [(1, 0), (2, 0)]


def test_full_load_does_not_return_to_center_of_small_visible_region():
    memory = WorldMemory()
    state = {
        "roundId": "test", "turnNo": 1, "cells": [[-2, 0], [0, 0], [1, 0], [2, 0]],
        "mice": [
            {"id": "m", "position": [1, 0], "speed": 5, "facing": "right",
             "pocket": {"coins": 5}},
        ],
    }
    orders = decide(state, memory)
    assert memory.get_estimated_center() == (0, 0)
    assert orders[0]["path"][-1] != [0, 0]

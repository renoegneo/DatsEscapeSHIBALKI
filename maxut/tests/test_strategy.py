from bot.decide import WorldMemory, decide
from timur.strategy import bfs_path


def test_loaded_mouse_waits_if_no_verified_continuation():
    state = {
        "roundId": "test", "turnNo": 1, "cells": [[0, 0]],
        "mice": [
            {"id": "m", "position": [0, 0], "speed": 5, "facing": "right",
             "pocket": {"coins": 5}},
        ],
    }
    assert decide(state, WorldMemory()) == []


def test_full_load_uses_verified_cells_when_exit_is_far():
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
    memory.visited_positions.update({(1, 0), (2, 0)})
    orders = decide(state, memory)
    assert orders[0]["path"] == [[1, 0], [2, 0]]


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
    assert orders == []



def test_scout_checks_route_while_carrier_delivers_one_coin():
    from unittest.mock import patch

    from timur import config, world_state

    mice = [
        {"id": "scout", "position": [-3, 1], "speed": 7, "hp": 100, "facing": "right"},
        {"id": "carrier", "position": [-3, 0], "speed": 5, "hp": 100, "facing": "right",
         "pocket": {"coins": 0}},
    ]
    state = {
        "roundId": "test", "turnNo": 1,
        "cells": [[x, y] for x in range(-5, 1) for y in (0, 1)],
        "coins": [[-4, 0]], "mice": mice,
    }
    memory = WorldMemory()
    with patch.object(config, "CENTER_HINT", (0, 0)), patch.object(world_state, "CENTER_HINT", (0, 0)):
        commands = {o["id"]: o for o in decide(state, memory)}
        assert (memory.scout_id, memory.carrier_id) == ("scout", "carrier")
        assert commands["carrier"]["path"][-1] == [-4, 0]
        assert len(commands["scout"]["path"]) == 1
        assert tuple(commands["scout"]["path"][0]) not in memory.visited_positions

        memory.observe_server_logs([{"message": "mouse old-round evacuated at [90 90]"}])
        assert memory.confirmed_exit is None
        memory.observe_server_logs([{"message": "mouse scout evacuated at [0 0]"}])
        assert memory.confirmed_exit == (0, 0)

        mice[1]["pocket"]["coins"] = 1
        memory.visited_positions.update({(-2, 0), (-1, 0)})
        commands = {o["id"]: o for o in decide({**state, "turnNo": 2}, memory)}
        assert commands["carrier"]["path"][-1] == [0, 0]


def test_completed_movement_alone_does_not_confirm_exit():
    memory = WorldMemory()
    memory.update({"roundId": "test", "turnNo": 8, "mice": [{"id": "m", "position": [0, 0]}]})
    memory.remember_paths(8, [{"id": "m", "path": [[1, 0]]}])
    memory.update({
        "roundId": "test", "turnNo": 9, "mice": [],
        "moves": [{"mouseId": "m", "requested": 1, "steps": 1, "position": [1, 0], "completed": True}],
    })
    assert memory.confirmed_exit is None
    memory.observe_server_logs([{"message": "mouse m evacuated with 1 coin"}])
    assert memory.confirmed_exit == (1, 0)


def test_visited_paths_include_only_server_steps_and_teleport_landing():
    memory = WorldMemory()
    memory.update({"roundId": "test", "turnNo": 1, "mice": [{"id": "m", "position": [0, 0]}]})
    memory.remember_paths(1, [{"id": "m", "path": [[1, 0], [2, 0], [3, 0]]}])
    memory.update({
        "roundId": "test", "turnNo": 2, "mice": [{"id": "m", "position": [1, 0]}],
        "moves": [{"mouseId": "m", "action": "move", "steps": 1, "requested": 3,
                   "reason": "wall", "position": [1, 0]}],
    })
    assert memory.visited_positions == {(0, 0), (1, 0)}
    memory.remember_paths(2, [{"id": "m", "path": [[1, 1], [1, 2], [1, 3]], "target": "enemy"}])
    memory.update({
        "roundId": "test", "turnNo": 3, "mice": [{"id": "m", "position": [6, 6]}],
        "moves": [{"mouseId": "m", "action": "dash", "steps": 2, "requested": 2,
                   "reason": "teleport", "position": [6, 6]}],
    })
    assert memory.visited_positions == {(0, 0), (1, 0), (1, 1), (1, 2), (6, 6)}
    memory.update({"roundId": "next", "turnNo": 1, "mice": [{"id": "new", "position": [8, 8]}]})
    assert memory.visited_positions == {(8, 8)}


def test_loaded_carrier_avoids_ball_crossing_middle_of_route():
    memory = WorldMemory()
    memory.reset("test")
    memory.confirmed_exit = (5, 0)
    memory.visited_positions = {(x, y) for x in range(6) for y in range(-3, 1)}
    state = {
        "roundId": "test", "turnNo": 1,
        "cells": [list(p) for p in memory.visited_positions],
        "mice": [{"id": "m", "position": [0, 0], "speed": 5, "facing": "right",
                  "hp": 100, "pocket": {"coins": 2}}],
        "traps": [{"type": "ball", "position": [2, -2], "facing": "down"}],
    }
    orders = decide(state, memory)
    assert orders[0]["path"]
    assert all(x != 2 or y < -2 for x, y in orders[0]["path"])
    assert [2, 0] not in orders[0]["path"]
    assert orders[0]["path"][0] == [1, 0] or orders[0]["path"][0] == [0, -1]


def test_heal_before_ball_only_when_start_is_currently_safe():
    memory = WorldMemory()
    memory.reset("test")
    memory.visited_positions.update({(0, 0), (0, 1)})
    state = {
        "roundId": "test", "turnNo": 5,
        "cells": [[0, 0], [0, 1]],
        "mice": [{"id": "m", "position": [0, 0], "speed": 5, "hp": 75, "facing": "right",
                  "pocket": {"coins": 1, "cheese": 1}}],
        "traps": [{"type": "ball", "position": [-8, 0], "facing": "right"}],
    }
    assert decide(state, memory) == [{"id": "m", "heal": 1}]
    memory.traps_reactivate_at[(0, 0)] = 5
    assert decide({**state, "turnNo": 6}, memory) == [{"id": "m", "path": [[0, 1]]}]



def test_scout_changes_branch_when_finishing_positions_repeat():
    from collections import deque
    from unittest.mock import patch

    from timur import config, world_state

    memory = WorldMemory()
    area = [[x, y] for x in range(-12, 13) for y in range(-3, 4)]
    mice = [
        {"id": f"m{i}", "position": [i - 3, 0], "speed": 7 if i in (0, 6) else 5,
         "hp": 100, "facing": "up"}
        for i in range(7)
    ]
    state = {"roundId": "test", "turnNo": 1, "cells": area, "mice": mice}
    with patch.object(config, "CENTER_HINT", (0, -30)), patch.object(world_state, "CENTER_HINT", (0, -30)):
        decide(state, memory)
        scout = memory.scout_id
        old = memory.scout_targets[scout]
        x, y = next(m["position"] for m in mice if m["id"] == scout)
        memory.recent_positions[scout] = deque([(x, y), (x, y + 1)] * 3, maxlen=6)
        decide({**state, "turnNo": 2}, memory)
        assert memory.scout_targets[scout] != old
        assert memory.scout_detours[scout][0] == old


def test_equally_suited_scout_with_cap_gets_priority():
    from unittest.mock import patch

    from timur import config, world_state

    memory = WorldMemory()
    mice = [
        {"id": "uncapped", "position": [-1, 0], "speed": 5, "hp": 100, "facing": "up"},
        {"id": "capped", "position": [1, 0], "speed": 5, "hp": 100, "facing": "up",
         "equipment": {"cap": True}},
    ]
    state = {"roundId": "test", "turnNo": 1, "mice": mice, "cells": [[-1, 0], [0, 0], [1, 0]]}
    with patch.object(config, "CENTER_HINT", (0, -20)), patch.object(world_state, "CENTER_HINT", (0, -20)):
        decide(state, memory)
    assert memory.scout_id == "capped"


def test_stalled_carrier_selects_unused_verified_staging_cell():
    from collections import deque

    from timur.strategy import staging_route

    memory = WorldMemory()
    memory.visited_positions = {(x, 0) for x in range(7)}
    memory.scout_passages = {(3, 0), (6, 0)}
    memory.recent_positions["carrier"] = deque([(0, 0)] * 6, maxlen=6)
    first = staging_route("carrier", (0, 0), memory, set(), 15, 5, None)
    assert first == [(1, 0), (2, 0), (3, 0)]
    memory.recent_positions["carrier"] = deque([(3, 0)] * 6, maxlen=6)
    second = staging_route("carrier", (3, 0), memory, set(), 25, 5, None)
    assert second == [(4, 0), (5, 0), (6, 0)]
    assert (3, 0) in memory.tried_staging["carrier"]



def test_period_four_loop_changes_staging_goal():
    from collections import deque

    from timur.strategy import staging_route

    memory = WorldMemory()
    memory.visited_positions = {(x, 0) for x in range(8)}
    memory.recent_positions["m"] = deque([(0, 0), (1, 0), (2, 0), (3, 0)] * 2, maxlen=10)
    assert memory.is_looping("m")
    path = staging_route("m", (3, 0), memory, set(), 21, 5, None)
    assert path and path[-1] == (6, 0)
    assert all(cell in memory.visited_positions for cell in path)



def test_guarded_dash_checks_travel_stopping_cell_and_target_cooldown():
    from timur.strategy import try_dash_attack

    memory = WorldMemory()
    memory.walkable = {(x, 0) for x in range(1, 7)}
    mouse = {"id": "m", "position": [0, 0], "facing": "right"}
    enemy = {"id": "e", "position": [5, 0], "seenBy": ["m"], "dashCooldown": 2}
    assert try_dash_attack(mouse, [enemy], memory, set(), 1) is not None
    assert try_dash_attack(mouse, [enemy], memory, set(), 1, reserved_stops=set()) is None

    memory.visited_positions.update({(x, 0) for x in range(1, 5)})
    order = try_dash_attack(mouse, [enemy], memory, set(), 1, reserved_stops=set())
    assert order["path"][-2:] == [[4, 0], [5, 0]]
    assert try_dash_attack(mouse, [enemy], memory, set(), 1, reserved_stops={(4, 0)}) is None
    enemy["dashCooldown"] = 0
    assert try_dash_attack(mouse, [enemy], memory, set(), 1, reserved_stops=set()) is None
    enemy["position"] = [1, 0]
    assert try_dash_attack(mouse, [enemy], memory, set(), 1, reserved_stops=set())["path"] == [[1, 0]]



def test_defensive_turn_only_for_visible_threat_before_movement(monkeypatch):
    mouse = {"id": "m", "position": [2, 0], "speed": 5, "facing": "up",
             "pocket": {"coins": 1}, "hp": 100}
    enemy = {"id": "e", "position": [5, 0], "facing": "left",
             "dashCooldown": 0, "seenBy": ["m"]}
    state = {"roundId": "test", "turnNo": 1, "cells": [[2, 0]], "mice": [mouse], "enemy": [enemy]}
    assert decide(state, WorldMemory()) == []
    monkeypatch.setenv("DATS_FACE_THREAT", "1")
    assert decide(state, WorldMemory()) == [{"id": "m", "facing": "right"}]
    enemy["seenBy"] = ["other"]
    assert decide(state, WorldMemory()) == []
    enemy["seenBy"] = ["m"]
    enemy["dashCooldown"] = 1
    assert decide(state, WorldMemory()) == []
    enemy["dashCooldown"] = 0
    mouse["immunityTurns"] = 2
    assert decide(state, WorldMemory()) == []



def test_checked_bfs_never_crosses_two_unknown_cells_in_a_row():
    memory = WorldMemory()
    memory.walkable = {(0, 0), (1, 0)}
    assert bfs_path((0, 0), {(3, 0)}, memory, set(), 1) == [(1, 0), (2, 0), (3, 0)]
    assert bfs_path((0, 0), {(3, 0)}, memory, set(), 1, unknown_goal_only=True) is None
    assert bfs_path((0, 0), {(2, 0)}, memory, set(), 1, unknown_goal_only=True) == [(1, 0), (2, 0)]


def test_scout_prefers_reaching_frontier_via_longer_checked_prefix():
    from timur.strategy import scout_route

    memory = WorldMemory()
    memory.walkable = {(0, 0), (1, 0), (-1, 0), (-2, 0)}
    memory.visited_positions = {(0, 0), (-1, 0), (-2, 0)}
    goals = {(2, 0), (-3, 0)}
    prior = scout_route((0, 0), goals, (0, 0), memory, set(), 1, 5, None)
    checked = scout_route((0, 0), goals, (0, 0), memory, set(), 1, 5, None, prefer_checked=True)
    assert prior == [(1, 0), (2, 0)]
    assert checked == [(-1, 0), (-2, 0), (-3, 0)]

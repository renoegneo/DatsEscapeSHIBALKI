from bot.decide import WorldMemory
from timur.strategy import BotStrategy, group_leaders, support_route
from collections import Counter


def test_two_stable_groups_and_merge_after_losses():
    mice = [{"id": str(i), "position": [i, 0]} for i in range(7)]
    memory = WorldMemory()
    memory.scout_ids = ("0", "6")
    groups = group_leaders(mice, memory)
    assert sorted(Counter(groups.values()).values()) == [3, 4]
    assert group_leaders(list(reversed(mice)), memory) == groups
    assert set(group_leaders(mice[:4], memory).values()) == {"0"}


def test_support_stays_verified_and_retreats_on_cooldown():
    memory = WorldMemory()
    memory.visited_positions.update((i, 0) for i in range(6))
    mouse = {"id": "f", "position": [0, 0], "speed": 5}
    assert support_route(mouse, (6, 0), memory, {(2, 0)}, 4, set()) == [(1, 0)]
    route = support_route(mouse, (6, 0), memory, set(), 4, {(4, 0)}, [(-1, 0)])
    assert route[-1] == (5, 0)
    assert set(route) <= memory.visited_positions


def test_follower_uses_leaders_planned_stop_without_claiming_it():
    memory = WorldMemory()
    memory.reset("r")
    memory.visited_positions.update((i, 0) for i in range(8))
    state = {"roundId": "r", "turnNo": 1, "size": [101, 5],
             "cells": list(memory.visited_positions), "mice": [
                 {"id": "a", "position": [0, 0], "speed": 5, "facing": "right"},
                 {"id": "b", "position": [5, 0], "speed": 6, "facing": "right"}]}
    trace = {}
    orders = BotStrategy(memory, flags={"DATS_FORMATION", "DATS_EXIT_ZONE"}).decide_turn(
        state, trace=trace)["mice"]
    assert trace["a"]["branch"] == "regroup"
    assert len({tuple(o["path"][-1]) for o in orders}) == 2



def test_alternate_can_pass_occupied_ally_but_stops_at_first_new_cell():
    from timur.strategy import alternate_step
    memory = WorldMemory()
    mouse = {"id": "m", "position": [0, 0], "speed": 5}
    memory.walkable.update({(0, 0), (1, 0), (2, 0), (3, 0)})
    memory.recent_positions["m"] = [(0, 0)]
    memory.visited_positions.update({(0, 0), (1, 0)})
    route = alternate_step(mouse, (4, 0), memory, set(), {(1, 0)}, 1)
    assert route == [(1, 0), (2, 0)]
    assert not alternate_step(mouse, (4, 0), memory, {(1, 0)}, {(1, 0)}, 1)

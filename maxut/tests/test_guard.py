import pytest
from bot.decide import WorldMemory
from timur.strategy import BotStrategy


def run(verified, flags=("DATS_CARRIER_GUARD",), **extra):
    memory = WorldMemory()
    memory.reset("r")
    memory.visited_positions.update(verified)
    memory.spawn_based_center = (100, 0)
    state = {"roundId": "r", "turnNo": 3, "cells": list(verified),
             "mice": [mouse("c", 0, 1)], **extra}
    trace = {}
    orders = BotStrategy(memory, flags=flags).decide_turn(state, trace=trace)["mice"]
    return {o["id"]: o.get("path") for o in orders}, trace


def mouse(mid, x, coins=0):
    return {"id": mid, "position": [x, 0], "speed": 5, "hp": 100,
            "pocket": {"coins": coins}, "facing": "right"}


@pytest.mark.parametrize("key", ["armors", "caps"])
def test_only_verified_gear(key):
    items = {key: [[1, 0]]}
    assert run([], **items)[0] == {}
    assert run([(1, 0)], flags=(), **items)[1]["c"]["branch"] != "carrier_gear"
    orders, trace = run([(1, 0)], **items)
    assert trace["c"]["branch"] == "carrier_gear"
    assert orders["c"] == [[1, 0]]


def test_only_one_helper_and_scouts_kept():
    mice = [mouse("c", 0, 1)] + [mouse(str(i), -i) for i in (4, 6, 20, 30)]
    for scout in mice[-2:]:
        scout["speed"] = 7
    orders, trace = run([(-i, 0) for i in range(1, 8)], mice=mice,
                        enemy=[mouse("enemy", 4)])
    helpers = [mid for mid, row in trace.items() if row["branch"] == "cover_carrier"]
    assert len(helpers) == 1
    assert orders[helpers[0]][-1] == [-2, 0]
    assert sum(row["role"] == "scout" for row in trace.values()) == 2

from bot.decide import WorldMemory
from timur.strategy import BotStrategy


def test_nearby_cheese_goes_to_wounded_scout_and_then_heals():
    memory = WorldMemory()
    memory.reset("r")
    memory.scout_ids = ("wounded",)
    mice = [
        {"id": "wounded", "position": [0, 0], "hp": 25, "speed": 5, "facing": "right"},
        {"id": "other", "position": [2, 0], "hp": 100, "speed": 5, "facing": "left"},
    ]
    state = {"roundId": "r", "turnNo": 1, "cells": [[0, 0], [1, 0], [2, 0]],
             "mice": mice, "cheese": [[1, 0]]}
    bot = BotStrategy(memory, flags={"DATS_SUPPLIES", "DATS_FORMATION"})
    orders = bot.decide_turn(state)["mice"]
    assert [o["id"] for o in orders if o.get("path", [[]])[-1] == [1, 0]] == ["wounded"]
    mice[0].update(position=[1, 0], pocket={"cheese": 1})
    state.update(turnNo=2, cheese=[])
    assert {"id": "wounded", "heal": 1} in bot.decide_turn(state)["mice"]


def test_supplier_cannot_send_cargo_to_unverified_pickup():
    memory = WorldMemory()
    state = {"roundId": "r", "turnNo": 1, "cells": [[0, 0], [1, 0]],
             "mice": [{"id": "m", "position": [0, 0], "hp": 25, "speed": 5,
                       "facing": "right", "pocket": {"coins": 1}}], "cheese": [[1, 0]]}
    assert not BotStrategy(memory, flags={"DATS_SUPPLIES"}).decide_turn(state)["mice"]

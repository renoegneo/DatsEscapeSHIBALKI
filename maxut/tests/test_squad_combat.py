from timur.strategy import BotStrategy
from timur.world_state import WorldMemory
from bot.validate import validate_orders


def mouse(mid, pos, face="right", **fields):
    return dict(id=mid, position=list(pos), facing=face, speed=8, **fields)


def fight(mice, enemy, cells=(), verified=(), traps=()):
    state = {"roundId": "r", "turnNo": 30, "cells": list(cells),
             "mice": mice, "enemy": [enemy], "traps": list(traps)}
    memory = WorldMemory()
    memory.reset("r")
    memory.visited_positions.update(verified)
    trace = {}
    commands = BotStrategy(memory, flags={"DATS_SQUAD_COMBAT", "DATS_FACE_THREAT"}).decide_turn(
        state, trace=trace)["mice"]
    assert not validate_orders(commands, mice, [enemy])[1]
    return {o["id"]: o for o in commands}, trace


def test_scout_and_loaded_carrier_can_finish_together():
    mice = [mouse("a", (0, 0)), mouse("b", (2, 0), "left", pocket={"coins": 1})]
    enemy = mouse("e", (1, 0), "left", hp=70, seenBy=["a", "b"], dashCooldown=0)
    orders, trace = fight(mice, enemy)
    assert trace["a"]["role"] == "scout"
    assert trace["b"]["role"] == "carrier"
    assert [orders[mid]["target"] for mid in ("a", "b")] == ["e", "e"]


def test_same_stop_and_spawn_immunity():
    mice = [mouse("a", (0, 0)), mouse("b", (1, 0))]
    enemy = mouse("e", (3, 0), hp=100, seenBy=["a", "b"])
    orders, _ = fight(mice, enemy, [(1, 0), (2, 0)])
    assert sum("target" in o for o in orders.values()) == 1
    mice[0]["immunityTurns"] = mice[1]["immunityTurns"] = 4
    orders, _ = fight(mice, enemy, [(1, 0), (2, 0)])
    assert all("target" not in o for o in orders.values())
    enemy["immunityTurns"] = 1
    enemy["hp"] = 10
    orders, _ = fight(mice, enemy, [(1, 0), (2, 0)])
    assert all("target" not in o for o in orders.values())


def test_cargo_requires_verified_dash_and_healing_takes_priority():
    mice = [mouse("a", (0, 0), pocket={"coins": 1})]
    enemy = mouse("e", (2, 0), hp=20, seenBy=["a"])
    assert "target" not in fight(mice, enemy, [(1, 0)])[0].get("a", {})
    assert fight(mice, enemy, [(1, 0)], [(1, 0)])[0]["a"]["target"] == "e"
    mice[0].update(hp=45, pocket={"coins": 1, "cheese": 1})
    assert fight(mice, enemy, [(1, 0)], [(1, 0)])[0]["a"]["heal"] == 1


def test_boots_save_cheese_and_personal_visibility_required():
    mice = [mouse("a", (0, 0), equipment={"boots": 1}, pocket={"cheese": 1})]
    enemy = mouse("e", (11, 0), hp=30, seenBy=["a"])
    cells = [(x, 0) for x in range(11)]
    order = fight(mice, enemy, cells)[0]["a"]
    assert order["target"] == "e" and not order.get("boost")
    enemy["seenBy"] = []
    assert "target" not in fight(mice, enemy, cells)[0].get("a", {})

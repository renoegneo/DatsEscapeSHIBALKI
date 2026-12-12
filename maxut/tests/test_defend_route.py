from bot.validate import validate_orders
from timur.strategy import BotStrategy
from timur.world_state import WorldMemory


def decide(enemy_x, *, previous=None, wing=False, immunity=0, hp=70):
    mice = [dict(id="a", position=[10, 50], speed=8, facing="right", immunityTurns=immunity)]
    if wing:
        mice.append(dict(id="b", position=[12, 50], speed=8, facing="left", pocket={"coins": 2}))
    enemy = dict(id="e", position=[enemy_x, 50], facing="left", hp=hp, dashCooldown=0,
                 seenBy=[m["id"] for m in mice])
    mem = WorldMemory()
    mem.reset("r")
    if previous is not None:
        mem.enemy_positions["e"] = (previous, 50)
        mem.remember_paths(19, [])
    arena = dict(roundId="r", turnNo=20, size=[101, 101], mice=mice, enemy=[enemy],
                 cells=[[x, 50] for x in range(8, 22)])
    trace = {}
    flags = {"DATS_DEFEND_ROUTE", "DATS_INTERCEPT", "DATS_EXIT_ZONE"}
    orders = BotStrategy(mem, flags=flags).decide_turn(arena, trace=trace)["mice"]
    assert not validate_orders(orders, mice, [enemy])[1]
    assert all(v["branch"] != "intercept" for v in trace.values())
    return orders


def test_close_threat_can_be_hit_by_scout_and_carrier():
    assert [o["target"] for o in decide(11, wing=True)] == ["e", "e"]


def test_do_not_chase_or_spend_immunity_on_an_easy_kill():
    assert decide(13, previous=15)[0]["target"] == "e"
    assert "target" not in decide(13, previous=11)[0]
    assert "target" not in decide(11, immunity=2, hp=10)[0]
    assert "target" not in decide(17, hp=10)[0]

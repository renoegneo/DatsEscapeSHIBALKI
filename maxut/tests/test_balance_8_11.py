import pytest
from bot.validate import validate_order
from timur.combat import approaching_threat, try_dash_attack
from timur.strategy import BotStrategy
from timur.world_state import WorldMemory
from timur.navigation import safe_move_prefix


def fighter(speed, cheese):
    return dict(id="a", position=[0, 0], facing="right", speed=speed,
                equipment={"boots": int(speed == 10)}, pocket={"cheese": cheese})


@pytest.mark.parametrize("speed,normal", [(8, 11), (10, 13)])
def test_distance_to_stop_not_target_and_boost_only_when_needed(monkeypatch, speed, normal):
    monkeypatch.setenv("DATS_BALANCE_8_11", "1")
    mem = WorldMemory()
    mem.walkable.update((x, 0) for x in range(20))
    for steps in (normal, normal + 1, normal + 3, normal + 4):
        # A low-HP target makes even the longest boosted attack worth evaluating.
        enemy = dict(id="e", position=[steps+1, 0], seenBy=["a"], hp=20)
        for cheese in (0, 1):
            mouse = fighter(speed, cheese)
            cmd = try_dash_attack(mouse, [enemy], mem, set(), 1, tactical=True, balanced=True)
            if steps > normal + 3 * cheese:
                assert cmd is None
                continue
            assert len(cmd["path"]) == steps + 1
            assert bool(cmd.get("boost")) == (steps > normal)
            assert validate_order(cmd, {"a": mouse}, [enemy]) is None
            if steps > normal:
                assert validate_order(dict(cmd, boost=False), {"a": mouse}, [enemy])
                assert validate_order(cmd, {"a": fighter(speed, 0)}, [enemy])


@pytest.mark.parametrize("speed,cheese,limit", [(8, 0, 11), (8, 1, 14), (10, 0, 13), (10, 1, 16)])
def test_approaching_enemy_range(speed, cheese, limit):
    mem = WorldMemory()
    mouse = fighter(8, 0)
    enemy = dict(fighter(speed, cheese), id="e", seenBy=["a"], facing="left", dashCooldown=0)
    mem.previous_enemy_positions["e"] = (limit+3, 0)
    for gap in (limit+1, limit+2):
        enemy["position"] = [gap, 0]
        threat = approaching_threat(mouse, [enemy], mem, balanced=True)
        assert bool(threat) == (gap == limit+1)


def test_no_boost_on_full_health_empty_target_at_max_distance():
    mem = WorldMemory()
    mem.walkable.update((x, 0) for x in range(18))
    enemy = dict(id="e", position=[17, 0], seenBy=["a"], hp=100)
    assert not try_dash_attack(fighter(10, 1), [enemy], mem, set(), 1, tactical=True, balanced=True)


def test_long_dash_only_to_protect_ally_on_checked_ground():
    def attack(checked, ally_x, cooldown):
        mem = WorldMemory()
        mem.reset("r")
        floor = [(x, 0) for x in range(13)]
        if checked:
            mem.visited_positions.update(floor)
        enemy = dict(id="e", position=[12, 0], seenBy=["a"], facing="left",
                     hp=10, dashCooldown=cooldown)
        ally = dict(fighter(8, 0), id="b", position=[ally_x, 1])
        arena = dict(roundId="r", turnNo=1, mice=[fighter(8, 0), ally], enemy=[enemy], cells=floor)
        flags = {"DATS_BALANCE_8_11", "DATS_DEFEND_ROUTE"}
        orders = BotStrategy(mem, flags=flags).decide_turn(arena)["mice"]
        return any("target" in o for o in orders)
    assert attack(True, 12, 2)
    assert not attack(False, 12, 2)
    assert not attack(True, 2, 2)
    assert not attack(True, 12, 0)


def test_scout_uses_eight_checked_steps_and_stops_on_first_unknown():
    mem = WorldMemory()
    path = [(x, 0) for x in range(1, 12)]
    mem.visited_positions.update(path)
    assert safe_move_prefix(path, 8, True, mem, set(), 1) == path[:8]
    mem.visited_positions.remove(path[3])
    assert safe_move_prefix(path, 8, True, mem, set(), 1) == path[:4]

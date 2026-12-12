from timur.strategy import BotStrategy
from timur.world_state import WorldMemory
from timur.navigation import spawn_routes


def test_column_takes_side_opening_and_keeps_distinct_stops():
    mem = WorldMemory()
    bot = BotStrategy(mem, flags={"DATS_SPAWN_EXIT", "DATS_EXIT_ZONE", "DATS_FORMATION",
                                    "DATS_SQUAD_COMBAT", "DATS_SCOUT_PROGRESS"})
    mice = [dict(id=str(i), position=[2+i//3, 49+i%3], hp=100, speed=8, facing="right")
            for i in range(7)]
    floor = {(x, y) for x in range(1, 5) for y in range(30, 71)}
    floor.update((x, 54) for x in range(5, 40))
    moves = []
    for turn in range(1, 17):
        visible = {(x+dx, y+dy) for x, y in (m["position"] for m in mice)
                   for dx in range(-6, 7) for dy in range(-6, 7)}
        arena = dict(roundId="r", size=[101, 101], turnNo=turn, moves=moves, mice=mice,
                     walls=list(visible - floor), cells=list(visible & floor))
        trace = {}
        orders = bot.decide_turn(arena, trace=trace)["mice"]
        paths = {o["id"]: o["path"] for o in orders if o.get("path")}
        moves = []
        for m in mice:
            path = paths.get(m["id"], [])
            if path:
                assert all(tuple(p) in floor for p in path)
                m["position"] = path[-1]
                moves.append(dict(mouseId=m["id"], steps=len(path), requested=len(path), position=path[-1]))
        assert len({tuple(m["position"]) for m in mice}) == 7
    assert sum(m["position"][0] >= 5 for m in mice) >= 5
    assert max(m["position"][0] for m in mice) >= 12


def test_spawn_path_rejects_trap_and_ball_even_at_intermediate_step():
    mem = WorldMemory()
    mem.spawn_origin = (2, 50)
    mem.depart_until = 20
    mem.walkable.update((x, 50) for x in range(2, 15))
    mem.visited_positions.update(mem.walkable)
    mice = [dict(id="a", position=[2, 50], speed=8)]
    def plan(danger):
        return spawn_routes(mice, [], (50, 50), mem, danger, set(), 2, set())
    assert plan(set())["a"][-1] == (10, 50)
    assert plan({(6, 50)})["a"][-1] == (5, 50)
    mem.traps_reactivate_at[(4, 50)] = 1
    assert plan(set())["a"] == [(3, 50)]

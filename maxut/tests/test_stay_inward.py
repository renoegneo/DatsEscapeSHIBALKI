from timur.navigation import scout_route, spawn_routes
from timur.world_state import WorldMemory


def test_departure_waits_for_rear_guard_but_has_deadline():
    mem = WorldMemory()
    mem.spawn_origin = (1, 50)
    mem.depart_until = 33
    mem.walkable.update((x, 50) for x in range(1, 31))
    mem.visited_positions.update(mem.walkable)
    mice = [dict(id=str(x), position=[x, 50], speed=8) for x in (10, 18, 20)]

    def plan(turn):
        return spawn_routes(mice, [], (50, 50), mem, set(), set(), turn, set(), together=True)

    assert plan(19)
    assert not plan(33)
    mice[0]["position"] = [14, 50]
    assert not plan(20)
    assert mem.depart_until == 20


def test_shared_corridor_is_better_than_reversing_but_dead_end_allows_return():
    mem = WorldMemory()
    mem.spawn_origin = (0, 50)
    mem.arena_center = (50, 50)
    mem.walkable.update((x, 50) for x in range(8, 22))
    start = (12, 50)
    inward = (22, 50)
    ring = (7, 50)

    def plan():
        return scout_route(start, {ring, inward}, mem.arena_center, mem, set(), 21,
                           8, None, other_route=mem.walkable, stay_inward=True)

    assert plan()[-1] == inward
    mem.walls.add((17, 50))
    assert plan()[-1] == ring


def test_comparable_forks_still_favor_a_different_route():
    mem = WorldMemory()
    mem.walkable.update({(0, 0), (1, 0), (0, 1)})
    assert scout_route((0, 0), {(2, 0), (0, 2)}, (30, 30), mem, set(), 1,
                       8, None, other_route={(1, 0)}, stay_inward=True)[-1] == (0, 2)

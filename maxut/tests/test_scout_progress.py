from bot.validate import validate_orders
from timur.navigation import safe_move_prefix, scout_route
from timur.strategy import BotStrategy, manhattan
from timur.world_state import WorldMemory


def test_eight_step_shuttle_between_two_openings():
    def run(progress):
        mem = WorldMemory()
        mem.walkable.update((x, 0) for x in range(9))
        mem.visited_positions.update(mem.walkable)
        stops = [(8, 0)]
        trail = set()
        previous = None
        for turn in range(1, 5):
            right = max(x for x, _ in mem.walkable) + 1
            route = scout_route(stops[-1], {(-1, 0), (right, 0)}, (4, 100), mem,
                                set(), turn, 8, None, prefer_checked=not progress,
                                recent_trail=trail if progress else None, previous_goal=previous)
            previous = route[-1]
            steps = safe_move_prefix(route, 8, True, mem, set(), turn)
            trail.update([stops[-1]] + steps[:-1])
            mem.walkable.update(steps)
            mem.visited_positions.update(steps)
            stops.append(steps[-1])
        return [x for x, _ in stops]

    assert run(False) == [8, 0, 8, 0, 8]
    assert run(True) == [8, 9, 10, 11, 12]


def test_scout_leaves_checked_corridor_but_can_backtrack_out_of_dead_end():
    mem = WorldMemory()
    corridor = {(x, 0) for x in range(9)}
    mem.walkable.update(corridor)
    mem.visited_positions.update(corridor)
    start = (8, 0)
    left, right = (-1, 0), (9, 0)
    trail = corridor - {start}

    def choose(danger):
        return scout_route(start, {left, right}, (4, 100), mem, danger, 10, 8, None,
                           recent_trail=trail, previous_goal=left)

    assert choose(set()) == [right]
    assert choose({right})[-1] == left
    mem.walls.add(right)
    assert choose(set())[-1] == left
    mem.traps_reactivate_at[(4, 0)] = 9
    assert choose(set()) is None


def test_scout_goal_preference_breaks_tie_only_for_reachable_goals():
    mem = WorldMemory()
    mem.walkable.add((0, 0))
    left, right = (-1, 0), (1, 0)
    for target in (left, right):
        assert scout_route((0, 0), {left, right}, (0, 20), mem, set(), 1, 5, None,
                           recent_trail=set(), previous_goal=target) == [target]


def test_trail_uses_completed_prefix_and_resets_on_teleport_gap_and_round():
    mem = WorldMemory()

    def frame(n, x, moves=(), rnd="r"):
        mem.update(dict(roundId=rnd, turnNo=n, moves=moves,
                        mice=[dict(id="a", position=[x, 0])]), track_progress=True)
        mem.scout_ids = ("a",)
        mem.remember_paths(n, [dict(id="a", path=[[x+1, 0], [x+2, 0], [x+3, 0]])])

    frame(1, 0)
    move = dict(mouseId="a", requested=3, steps=2, position=[2, 0])
    frame(2, 2, [move])
    assert list(mem.scout_trails["a"]) == [(0, 0), (1, 0)]
    assert (3, 0) not in mem.visited_positions
    mem.scout_targets["a"] = (4, 0)
    frame(3, 30, [dict(move, reason="teleport", position=[30, 0])])
    assert not mem.scout_trails and not mem.scout_targets
    frame(4, 32, [dict(move, position=[32, 0])])
    assert mem.scout_trails
    frame(6, 32)
    assert not mem.scout_trails
    frame(7, 34, [dict(move, position=[34, 0])])
    assert mem.scout_trails
    frame(8, 0, rnd="next")
    assert not mem.scout_trails


def test_two_scouts_advance_with_followers_in_open_space():
    flags = {"DATS_EXIT_ZONE", "DATS_NAV_KNOWN", "DATS_SCOUT_PROGRESS",
             "DATS_FORMATION", "DATS_VISIBLE_ADVANCE"}
    mem = WorldMemory()
    bot = BotStrategy(mem, flags=flags)
    mice = [dict(id=str(i), position=[5+i//3, 10+i%3], hp=100, speed=8, facing="right")
            for i in range(7)]
    moves = []
    starts = {m["id"]: tuple(m["position"]) for m in mice}
    for n in range(1, 41):
        floor = {(x+dx, y+dy) for x, y in (m["position"] for m in mice)
                 for dx in range(-4, 5) for dy in range(-4, 5)}
        arena = dict(roundId="r", turnNo=n, mice=mice, cells=list(floor),
                     size=[823, 823], moves=moves)
        orders = bot.decide_turn(arena)["mice"]
        assert not validate_orders(orders, mice, [])[1]
        paths = {o["id"]: o["path"] for o in orders}
        moves = []
        for m in mice:
            mid = m["id"]
            path = paths[mid]
            if mid in mem.scout_ids:
                assert all(tuple(p) in mem.visited_positions for p in path[:-1])
            m["position"] = path[-1]
            moves.append(dict(mouseId=mid, steps=len(path), requested=len(path),
                              position=path[-1], completed=True, action="move"))
        assert len({tuple(m["position"]) for m in mice}) == 7
        assert all(any(m != other and manhattan(m["position"], other["position"]) <= 6
                       for other in mice) for m in mice)
    assert len(mem.scout_ids) == 2
    assert all(manhattan(starts[m["id"]], m["position"]) >= 25 for m in mice)
    assert all(len(mem.scout_trails[mid]) == 24 for mid in mem.scout_ids)

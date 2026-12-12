from timur.strategy import BotStrategy
from timur.world_state import WorldMemory


def test_solo_leaves_dead_end_for_several_turns_before_probing():
    memory = WorldMemory()
    memory.reset("r")
    bot = BotStrategy(memory, flags={"DATS_EXIT_ZONE", "DATS_SOLO_CARRIER_PROBE",
                                     "DATS_CARRIER_FRONTIER"})
    corridor = {(x, 50) for x in range(5, 19)}
    memory.walkable.update(corridor)
    memory.visited_positions.update(corridor)
    memory.walls = {(x, y) for x in range(5, 19) for y in (49, 51)} | {(19, 50)}
    mouse = dict(id="a", position=[18, 50], speed=5, hp=100, pocket={"coins": 4})
    moves = []
    for turn, end in enumerate((13, 8, 4), 1):
        arena = dict(roundId="r", size=[101, 101], turnNo=turn, moves=moves, mice=[mouse])
        path = bot.decide_turn(arena)["mice"][0]["path"]
        assert path[-1] == [end, 50]
        assert all(tuple(p) in corridor for p in path[:-1])
        mouse["position"] = path[-1]
        moves = [dict(mouseId="a", steps=len(path), requested=len(path), position=path[-1])]
    assert memory.carrier_goal == (4, 50)


def test_new_wall_invalidates_solo_goal_and_probe_stops_at_first_unverified():
    from timur.navigation import frontier_route, safe_move_prefix
    mem = WorldMemory()
    mem.visited_positions.add((0, 0))
    mem.walkable.update({(0, 0), (1, 0), (2, 0)})
    mem.walls.add((-1, 0))
    path = frontier_route((0, 0), (100, 0), mem, set(), 1, 5, None, (-1, 0))
    assert path[-1] == (3, 0)
    assert safe_move_prefix(path, 5, True, mem, set(), 1) == [(1, 0)]

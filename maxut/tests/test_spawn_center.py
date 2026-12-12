from timur.world_state import WorldMemory


def test_spawn_center_observation_uses_arena_team_size_seven():
    memory = WorldMemory()
    # Three well-separated spawn locations define a circle around the map center.
    for index, (x, y) in enumerate(((0, 100), (86, -50), (-86, -50))):
        mice = [{"id": f"s{index}-m{i}", "position": [x, y]} for i in range(7)]
        memory._observe_spawn(mice)

    assert memory.roster_size == 7
    assert memory.spawn_based_center == (0, 0)


def test_spawn_observation_ignores_partial_squad_after_size_is_known():
    memory = WorldMemory()
    memory._observe_spawn([{"id": f"m{i}", "position": [0, 0]} for i in range(7)])

    memory._observe_spawn([{"id": f"new{i}", "position": [100, 0]} for i in range(5)])

    assert memory.roster_size == 7
    assert memory.spawn_centers == [(0, 0)]

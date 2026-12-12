from timur.strategy import visible_inward_route
from timur.world_state import WorldMemory


def test_visible_advance_uses_safe_inward_alternative():
    memory = WorldMemory()
    memory.walkable.update({(0, 0), (1, 0), (2, 0), (3, 0), (4, 0),
                            (0, 1), (1, 1), (2, 1), (3, 1)})
    route = visible_inward_route(
        (0, 0), (20, 1), memory, {(2, 0)}, 1, 4, {(2, 1)}, None,
    )
    assert route[-1] == (3, 1)
    assert (2, 0) not in route
    assert set(route) <= memory.walkable
    assert visible_inward_route((0, 0), (20, 1), memory, {(1, 0), (0, 1)}, 1, 4, set(), None) is None

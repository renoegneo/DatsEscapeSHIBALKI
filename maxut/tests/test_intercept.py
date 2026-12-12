from timur.strategy import intercept_route
from timur.world_state import WorldMemory


def test_intercept_requires_backup_and_checked_floor():
    memory = WorldMemory()
    mouse = {"id": "m", "position": [2, 3], "hp": 100}
    partner = {"id": "p", "position": [3, 4], "hp": 75}
    enemy = {"id": "e", "position": [10, 3]}

    def route(allies, danger=None):
        return intercept_route(mouse, allies, [enemy], [823, 823], memory, 5, danger or set(), set())

    assert not route([partner])
    memory.visited_positions.update((x, 3) for x in range(2, 7))
    assert not route([mouse])
    assert not route([partner], {(3, 3)})
    assert route([partner]) == [(3, 3), (4, 3)]
    enemy["immunityTurns"] = 4
    assert not route([partner])
    enemy["immunityTurns"] = 0
    mouse["dashCooldown"] = 3
    assert not route([partner])

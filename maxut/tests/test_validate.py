from bot.validate import validate_order


def mouse(speed=3):
    return {"id": 1, "position": [0, 0], "speed": speed}


def test_diagonal_is_invalid():
    assert validate_order({"mouseId": 1, "path": [[1, 1]]}, {1: mouse()})


def test_gap_is_invalid():
    assert validate_order({"mouseId": 1, "path": [[2, 0]]}, {1: mouse()})


def test_path_over_speed_is_invalid():
    assert validate_order({"mouseId": 1, "path": [[1, 0], [1, 1], [2, 1], [2, 2]]}, {1: mouse()})


def test_neighbor_path_is_valid():
    assert validate_order({"mouseId": 1, "path": [[1, 0], [1, 1]]}, {1: mouse()}) is None

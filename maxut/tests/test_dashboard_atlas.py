from types import SimpleNamespace

from dashboard.server import atlas


def recording(frames, orders=None):
    return SimpleNamespace(keys=sorted(frames), frames=frames, orders=orders or {})


def row(x, **fields):
    return dict(size=[823, 823], mice=[dict(id="m", hp=100, position=[x, 411])], **fields)


def test_round_filter_cursor_and_restart():
    first = recording({("other", 1): row(411), ("r", 2): row(400, cells=[[400, 411]])})
    second = recording({("r", 4): row(60), ("r", 5): row(411)})
    data = atlas([first, second], "r", 4)
    assert data["prior"] == [[400, 411, "floor"]]
    assert data["best"] == [11, 2, [400, 411]]
    assert data["pace"] is None
    assert data["tracks"]["m"] == [[[400, 411]], [[60, 411]]]


def test_partial_path_teleport_and_death():
    log = recording({
        ("r", 1): row(20),
        ("r", 2): row(21, moves=[dict(mouseId="m", position=[21, 411], steps=1)]),
        ("r", 3): row(120, moves=[dict(mouseId="m", position=[120, 411], reason="teleport")]),
        ("r", 4): dict(moves=[dict(mouseId="m", position=[121, 411], reason="trap", alive=False)]),
    }, {("r", 1): {"m": dict(path=[[21, 411], [22, 411]])}})
    data = atlas([log], "r", 4)
    assert data["tracks"]["m"] == [[[20, 411], [21, 411]], [[120, 411]]]
    assert data["deaths"] == [[121, 411, 4, "m", "trap"]]
    assert data["traps"] == [[121, 411, 4, "trap"]]
    assert data["pace"] is None
    assert atlas([log], "r", 2)["pace"] == 1


def test_recall_and_evacuation_not_deaths():
    for reason in ("recall", "evacuated"):
        log = recording({("r", 2): dict(moves=[dict(mouseId="m", reason=reason,
                                                     alive=False, position=[411, 411])])})
        assert not atlas([log], "r", 2)["deaths"]

def test_portal_entry_from_executed_prefix_not_landing():
    from dashboard.server import teleport_entry
    log = recording({("r",1): row(20)}, {("r",1): {"m": dict(path=[[21,411],[22,411]])}})
    move = dict(mouseId="m", reason="teleport", requested=2, steps=1, position=[200,200])
    assert teleport_entry(log, ("r",2), move) == [21,411]
    assert teleport_entry(log, ("r",3), move) is None
    assert teleport_entry(log, ("r",2), dict(move,steps=3)) is None

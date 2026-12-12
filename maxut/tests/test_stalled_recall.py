from bot.validate import validate_orders
from timur.strategy import BotStrategy
from timur.world_state import WorldMemory


def tick(memory, n, count=2, coins=0, x=10, rnd="r", cells=(), flags=("DATS_STALLED_RECALL",)):
    mice = [dict(id=str(i), position=[x, 100+i], pocket={"coins": coins if not i else 0},
                 hp=100, speed=5, facing="right") for i in range(count)]
    arena = dict(roundId=rnd, turnNo=n, size=[201, 201], mice=mice, cells=cells)
    orders = BotStrategy(memory, flags=flags).decide_turn(arena)["mice"]
    assert not validate_orders(orders, mice, [])[1]
    return [o for o in orders if o.get("recall")]


def test_recall_all_only_once_after_25_stalled_turns():
    mem = WorldMemory()
    for n in range(1, 26):
        assert not tick(mem, n)
    assert tick(mem, 26) == [{"id": "0", "recall": True}, {"id": "1", "recall": True}]
    assert not tick(mem, 27)


def test_no_recall_with_cargo_or_progress_or_too_little_time():
    for options in (dict(coins=4, count=1), dict(x=60), dict(count=3), dict(flags=())):
        mem = WorldMemory()
        for n in range(1, 30):
            assert not tick(mem, n, **options)
    mem = WorldMemory()
    for n in range(820, 880):
        assert not tick(mem, n)


def test_recall_timer_resets_on_changes():
    for change in (dict(x=15), dict(cells=[[20, 20]]), dict(rnd="s"), dict(count=1)):
        mem = WorldMemory()
        for n in range(1, 26):
            assert not tick(mem, n)
        assert not tick(mem, 26, **change)
        assert not tick(mem, 28, **change)

from timur.strategy import BotStrategy
from timur.world_state import WorldMemory
from bot.validate import validate_orders


FLAGS = {"DATS_CONVOY_ENTRY", "DATS_EXIT_ZONE", "DATS_FAST_SCOUT", "DATS_BALANCE_8_11",
         "DATS_FORMATION", "DATS_SCOUT_PROGRESS"}


def mouse(mid, x, hp=100, cap=0, coins=0):
    return dict(id=mid,position=[x,100],hp=hp,speed=8,facing="right",
                equipment={"cap":cap},pocket={"coins":coins,"cheese":0})


def test_wounded_leader_is_replaced_and_moves_to_checked_cheese():
    mem=WorldMemory()
    mem.reset("r")
    mem.scout_ids=("old",)
    mem.visited_positions.update((x,100) for x in range(40,70))
    mice=[mouse("old",52,50),mouse("new",51,100,1),mouse("carrier",50,100,0,2)]
    arena=dict(roundId="r",turnNo=1,size=[201,201],mice=mice,
               cells=[[x,100] for x in range(40,70)],cheese=[[49,100]])
    trace={}
    orders=BotStrategy(mem,flags=FLAGS).decide_turn(arena,trace=trace)["mice"]
    assert mem.scout_ids==("new",)
    assert trace["old"]["branch"]=="recover_cheese"
    assert next(o for o in orders if o["id"]=="old")["path"][-1]==[49,100]
    assert not validate_orders(orders,mice,[])[1]


def test_no_attacks_near_ring_but_joint_counterattack_inside():
    for x, expected in ((10,False),(60,True)):
        mem=WorldMemory()
        mem.reset("r")
        mice=[mouse("a",x),dict(mouse("b",x+2),facing="left")]
        enemy=dict(mouse("e",x+1),seenBy=["a","b"],dashCooldown=1,hp=70)
        trace={}
        orders=BotStrategy(mem,flags=FLAGS).decide_turn(dict(
            roundId="r",turnNo=1,size=[201,201],mice=mice,enemy=[enemy],
            cells=[[i,100] for i in range(x-4,x+8)]),trace=trace)["mice"]
        assert sum("target" in o for o in orders)==(2 if expected else 0)
        assert not validate_orders(orders,mice,[enemy])[1]


def test_follower_uses_checked_trail_around_corner():
    from collections import deque
    from timur.squad import convoy_route
    mem=WorldMemory()
    path=[(0,0),(1,0),(2,0),(2,1),(2,2),(2,3)]
    mem.visited_positions.update(path)
    mem.walkable.update(path)
    mem.scout_trails["leader"]=deque(path)
    follower=dict(mouse("f",0),position=[0,0])
    route=convoy_route(follower,"leader",(2,3),mem,set(),1,{(2,3)})
    assert route[-1]==(2,2)
    assert set(route)<=mem.visited_positions
    mem.walls.add((2,1))
    route=convoy_route(follower,"leader",(2,3),mem,set(),1,{(2,3)})
    assert route[-1]==(2,0)

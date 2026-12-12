import pytest
from timur.navigation import scout_move_prefix
from timur.strategy import BotStrategy
from timur.world_state import WorldMemory


@pytest.mark.parametrize("hp,cap,coins,length", [(100,0,0,6),(100,1,0,8),(50,1,0,2),(100,1,1,1)])
def test_visible_exploration_budget(hp, cap, coins, length):
    memory = WorldMemory()
    path = [(x,0) for x in range(1,10)]
    memory.walkable.update(path)
    mouse = dict(speed=8,hp=hp,equipment={"cap":cap},pocket={"coins":coins})
    assert scout_move_prefix(path,mouse,memory,set(),1) == path[:length]


def test_stops_at_fog_trap_and_middle_ball():
    memory = WorldMemory()
    path = [(x,0) for x in range(1,10)]
    memory.walkable.update(path[:5])
    mouse = dict(speed=8,hp=100,equipment={"cap":1})
    assert scout_move_prefix(path,mouse,memory,set(),1) == path[:5]
    assert scout_move_prefix(path,mouse,memory,{(3,0)},1) == path[:2]
    memory.traps_reactivate_at[(2,0)] = 1
    assert scout_move_prefix(path,mouse,memory,set(),1) == path[:1]


def test_multiple_turns_explore_visible_corridor_and_followers_stay_checked():
    from bot.validate import validate_orders
    bot = BotStrategy(WorldMemory(), flags={"DATS_FAST_SCOUT","DATS_EXIT_ZONE","DATS_SCOUT_PROGRESS",
                                           "DATS_NAV_KNOWN","DATS_FORMATION","DATS_STAY_INWARD"})
    mice=[dict(id=str(i),position=[10-i,50],speed=8,hp=100,facing="right") for i in range(3)]
    moves=[]
    for turn in range(1,8):
        visible={(x,50) for m in mice for x in range(m["position"][0]-4,m["position"][0]+9)}
        walls={(x,y) for x,_ in visible for y in (49,51)}
        arena=dict(roundId="t",turnNo=turn,size=[201,101],mice=mice,cells=list(visible),walls=list(walls),moves=moves)
        trace={}
        orders=bot.decide_turn(arena,trace=trace)["mice"]
        assert not validate_orders(orders,mice,[])[1]
        moves=[]
        for m in mice:
            path=next((o.get("path",[]) for o in orders if o["id"]==m["id"]),[])
            assert all(tuple(p) in visible for p in path)
            if path:
                if trace[m["id"]]["role"] != "scout":
                    assert all(tuple(p) in bot.memory.visited_positions for p in path[:-1])
                m["position"]=path[-1]
                moves.append(dict(mouseId=m["id"],position=path[-1],requested=len(path),steps=len(path)))
    assert max(m["position"][0] for m in mice) >= 40

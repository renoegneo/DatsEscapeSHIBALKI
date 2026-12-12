"""Состав групп, прикрытие и снабжение."""
from collections import deque

if __package__:
    from .combat import needs_heal
    from .navigation import bfs_path, manhattan
else:
    from combat import needs_heal
    from navigation import bfs_path, manhattan


def alternate_step(mouse, anchor, memory, danger, blocked, turn_no):
    """Leave a blocked lane via checked floor, ending on at most one new tile."""
    pos = tuple(mouse["position"])
    speed = mouse.get("speed", 5)
    recent = memory.recent_positions[mouse["id"]]
    radius = min(4, speed)
    goals = set()
    for dx in range(-radius, radius + 1):
        reach = radius - abs(dx)
        for dy in range(-reach, reach + 1):
            point = (pos[0] + dx, pos[1] + dy)
            if point not in memory.walkable or point in blocked or point in recent:
                continue
            if anchor and manhattan(point, anchor) > max(6, manhattan(pos, anchor)):
                continue
            goals.add(point)
    if not goals:
        return None
    # Search only the verified interior. The first new tile ends this turn.
    return bfs_path(pos, goals, memory, danger, turn_no, max_dist=radius, danger_steps=speed,
                    domain=memory.visited_positions | goals, unknown_goal_only=True)


def group_leaders(mice, memory):
    """Keep two nearby teams with stable leaders. Merge at four survivors."""
    if not mice:
        memory.squad_leaders = {}
        return {}
    by_id = {m["id"]: m for m in mice}
    leader_count = 2 if len(mice) >= 5 else 1
    leaders = sorted(by_id, key=lambda mid: (
        mid not in memory.scout_ids,
        memory.squad_leaders.get(mid) != mid,
        bool(by_id[mid].get("pocket", {}).get("coins")),
        -by_id[mid].get("hp", 100), mid,
    ))[:leader_count]
    assigned = {mid: mid for mid in leaders}
    capacity = (len(mice) + leader_count - 1) // leader_count
    # A short detour is cheaper than swapping teams at every junction.
    pairs = []
    for mid in by_id.keys() - assigned.keys():
        for leader in leaders:
            distance = manhattan(by_id[mid]["position"], by_id[leader]["position"])
            cost = distance - 4 * (memory.squad_leaders.get(mid) == leader)
            pairs.append((cost, mid, leader))
    for _, mid, leader in sorted(pairs):
        if mid not in assigned and list(assigned.values()).count(leader) < capacity:
            assigned[mid] = leader
    memory.squad_leaders = assigned
    return assigned


def convoy_route(mouse, leader_id, anchor, memory, danger, turn_no, blocked):
    """Follow the furthest reachable point on the leader's confirmed trail."""
    pos = tuple(mouse["position"])
    speed = mouse.get("speed", 8)
    trail = list(memory.scout_trails.get(leader_id, ()))
    trail.append(anchor)
    checked = memory.visited_positions
    for goal in dict.fromkeys(reversed(trail)):
        if goal == pos or goal in blocked or goal not in checked:
            continue
        route = bfs_path(pos, {goal}, memory, danger, turn_no, max_dist=80,
                         danger_steps=speed, domain=checked)
        if not route:
            continue
        steps = route[:speed]
        while steps and steps[-1] in blocked:
            steps.pop()
        if steps:
            return steps
    return None


def support_route(mouse, anchor, memory, danger, turn_no, blocked, retreat_from=()):
    """Reach a checked stop near an ally, or step out of range on cooldown."""
    pos = tuple(mouse["position"])
    speed = mouse.get("speed", 5)
    recent = set(memory.recent_positions.get(mouse["id"], ()))
    queue = deque([(pos, 0)])
    parent = {pos: None}
    best = None

    def rank(point):
        distance = manhattan(point, anchor)
        gap = min((manhattan(point, enemy) for enemy in retreat_from), default=0)
        return (min(gap, 10), -abs(distance - 2))

    best_rank = rank(pos)
    while queue:
        point, steps = queue.popleft()
        if steps >= speed:
            continue
        x, y = point
        for nxt in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if nxt in parent or nxt not in memory.visited_positions or nxt in memory.walls:
                continue
            if (point, nxt) in memory.blocked_spawn_entries or nxt in danger or memory.is_trap_dangerous(nxt, turn_no):
                continue
            parent[nxt] = point
            queue.append((nxt, steps + 1))
            if nxt in blocked or nxt in recent or (retreat_from and manhattan(nxt, anchor) > max(6, manhattan(pos, anchor))):
                continue
            score = rank(nxt)
            if score > best_rank:
                best_rank, best = score, nxt
    if best is None:
        return None
    route = []
    while best != pos:
        route.append(best)
        best = parent[best]
    return route[::-1]


def supply_routes(mice, arena, memory, danger, next_ball, blocked, attackers, zone):
    """Assign visible pickups reachable this turn. Prefer a wounded mouse without cheese."""
    cheese = {tuple(c[:2]) for c in arena.get("cheese", [])}
    armor = {tuple(c[:2]) for c in arena.get("armors", [])}
    caps = {tuple(c[:2]) for c in arena.get("caps", [])}
    bags = {tuple(b["position"]) for b in arena.get("bags", [])}
    goals = (cheese | armor | caps | bags) - blocked - next_ball - zone
    if not goals:
        return {}
    bids = []
    turn_no = arena["turnNo"]
    for mouse in mice:
        mid = mouse["id"]
        pos = tuple(mouse["position"])
        if (mid in attackers or pos in danger or memory.is_trap_dangerous(pos, turn_no)
                or needs_heal(mouse, next_ball) or (zone and manhattan(pos, memory.arena_center) <= 25)):
            continue
        speed = mouse.get("speed", 5)
        pocket = mouse.get("pocket", {})
        equipment = mouse.get("equipment", {})
        loaded = bool(pocket.get("coins"))
        hp = mouse.get("hp", 100)
        for goal in goals:
            if manhattan(pos, goal) > speed or goal == memory.last_collision_destinations.get(mid):
                continue
            if goal in cheese and not pocket.get("cheese"):
                priority = 0 if hp <= 50 else 1
            elif (goal in armor and not equipment.get("armor")) or (goal in caps and not equipment.get("cap")):
                priority = 2
            elif goal in bags and manhattan(pos, goal) <= 3 and not loaded:
                priority = 3
            else:
                continue
            route = bfs_path(
                pos, {goal}, memory, danger, turn_no, max_dist=speed, danger_steps=speed,
                domain=memory.visited_positions if loaded else memory.visited_positions | {goal},
                unknown_goal_only=True,
            )
            if not route:
                continue
            bids.append((priority, len(route), hp, mid, goal, route))
    assigned = {}
    taken = set()
    for _, _, _, mid, goal, route in sorted(bids):
        if mid not in assigned and goal not in taken:
            assigned[mid] = route
            taken.add(goal)
    return assigned


def reconnect_carrier(mice, cargo, memory, danger, turn_no, unavailable):
    """Send one unladen mouse to verify a passage to an isolated landing."""
    if cargo is None or len(mice) < 2:
        return {}
    x, y = cargo
    neighbors = {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)}
    exits = {p for p in neighbors if p not in memory.walls and p not in danger
             and (cargo, p) not in memory.blocked_spawn_entries
             and not memory.is_trap_dangerous(p, turn_no)}
    if not exits or exits & memory.visited_positions:
        return {}
    candidates = []
    for m in mice:
        mid = m["id"]
        pos = tuple(m["position"])
        if (mid in unavailable or m.get("pocket", {}).get("coins")
                or manhattan(pos, cargo) > 24 or pos in danger
                or memory.is_trap_dangerous(pos, turn_no)):
            continue
        route = bfs_path(pos, exits, memory, danger | {cargo}, turn_no, max_dist=32,
                         danger_steps=m.get("speed", 5), allow_unknown=False,
                         avoid_stop=memory.last_collision_destinations.get(mid))
        if route:
            candidates.append((len(route), not bool(m.get("equipment", {}).get("cap")),
                               -m.get("hp", 100), mid, route))
    if not candidates:
        return {}
    _, _, _, mid, route = min(candidates)
    return {mid: route}


def intercept_route(mouse, allies, enemies, arena_size, memory, turn_no, danger, blocked):
    """Approach a vulnerable opponent near the rim without leaving friendly support."""
    pos = tuple(mouse["position"])
    if (not arena_size or len(arena_size) != 2 or not all(type(v) is int and v >= 5 for v in arena_size)
            or mouse.get("dashCooldown", 0) or mouse.get("hp", 100) <= 50
            or mouse.get("pocket", {}).get("coins") or memory.is_looping(mouse["id"])):
        return None
    width, height = arena_size
    if min(pos[0], pos[1], width - pos[0] - 1, height - pos[1] - 1) > min(width, height) // 8:
        return None
    allies = [tuple(a["position"]) for a in allies if a["id"] != mouse["id"]
              and manhattan(pos, a["position"]) <= 6 and a.get("hp", 100) > 25]
    if not allies:
        return None
    nearby = [e for e in enemies if manhattan(pos, e["position"]) <= 14]
    if len(nearby) > len(allies) + 1:
        return None
    targets = [e for e in nearby if not e.get("immunityTurns") and manhattan(pos, e["position"]) > 4]
    if not targets:
        return None
    enemy = min(targets, key=lambda e: (e.get("hp", 100), manhattan(pos, e["position"])))
    target = tuple(enemy["position"])
    gap = manhattan(pos, target)
    recent = memory.recent_positions.get(mouse["id"], ())
    goals = set()
    for dx in range(-4, 5):
        for dy in range(-4 + abs(dx), 5 - abs(dx)):
            point = (pos[0] + dx, pos[1] + dy)
            if point not in memory.visited_positions or point in blocked or point in recent:
                continue
            if not 3 <= manhattan(point, target) <= gap - 2:
                continue
            if any(manhattan(point, other["position"]) < 3 for other in nearby):
                continue
            if any(manhattan(point, ally) <= 6 for ally in allies):
                goals.add(point)
    if goals:
        return bfs_path(pos, goals, memory, danger, turn_no, max_dist=min(4, mouse.get("speed", 5)),
                        domain=memory.visited_positions, danger_steps=4)
    return None

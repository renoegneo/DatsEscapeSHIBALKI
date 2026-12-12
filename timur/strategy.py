from collections import deque
from math import dist
from typing import NamedTuple
if __package__:
    from . import config
    from .world_state import Point, WorldMemory
else:
    import config
    from world_state import Point, WorldMemory


BALL_STEPS_PER_TURN = 6


def manhattan(a: Point, b: Point) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def get_dir_vectors(y_up_sign: int | None) -> dict[str, Point]:
    up_y = -1 if y_up_sign is None else y_up_sign
    return {
        "right": (1, 0),
        "left": (-1, 0),
        "up": (0, up_y),
        "down": (0, -up_y),
    }


def direction_between(src: Point, dst: Point, y_up_sign: int | None) -> str | None:
    dx, dy = dst[0] - src[0], dst[1] - src[1]
    for name, (vx, vy) in get_dir_vectors(y_up_sign).items():
        if (dx, dy) == (vx, vy):
            return name
    return None


def ball_trajectory(position: Point, velocity: Point, walls: set[Point], steps: int) -> list[Point]:
    x, y = position
    vx, vy = velocity
    path = [position]
    for _ in range(steps):
        nxt = (x + vx, y + vy)
        if nxt in walls:
            vx, vy = -vx, -vy
            nxt = (x + vx, y + vy)
            if nxt in walls:
                break
        x, y = nxt
        path.append(nxt)
    return path


def predict_ball_danger_cells(
    traps: list[dict], y_up_sign: int | None, walls: set[Point], *, next_turn: bool = False,
) -> set[Point]:
    directions = get_dir_vectors(y_up_sign)
    horizon = BALL_STEPS_PER_TURN * (2 if next_turn else 1)
    danger: set[Point] = set()
    for trap in traps:
        if trap.get("type") != "ball" or not trap.get("active", True):
            continue
        path = ball_trajectory(
            tuple(trap["position"]), directions.get(trap.get("facing", ""), (0, 0)), walls, horizon,
        )
        if next_turn:
            danger.update(path[min(BALL_STEPS_PER_TURN, len(path) - 1):])
        else:
            danger.update(path)
    return danger


def hidden_ball_danger_cells(traps: list[dict], memory: WorldMemory, turn_no: int) -> set[Point]:
    """Учитывает коридор недавно видимого шара, пока его точное положение неизвестно."""
    directions = get_dir_vectors(memory.y_up_sign)
    visible_balls = [trap for trap in traps if trap.get("type") == "ball"]
    danger: set[Point] = set()
    for (position, facing), seen_at in memory.ball_sightings.items():
        age = turn_no - seen_at
        if age <= 0 or facing not in directions:
            continue
        vx, vy = directions[facing]
        x, y = position
        if any(
            (other["position"][0] == x if vy else other["position"][1] == y)
            and manhattan(position, tuple(other["position"])) <= BALL_STEPS_PER_TURN * age
            and (other.get("facing") in ("up", "down")) == bool(vy)
            for other in visible_balls
        ):
            continue
        danger.add(position)
        for sign in (-1, 1):
            for step in range(1, BALL_STEPS_PER_TURN * (age + 1) + 1):
                point = (x + sign * step * vx, y + sign * step * vy)
                if point in memory.walls:
                    break
                danger.add(point)
    return danger


def bfs_path(
    start: Point,
    goals: set[Point],
    memory: WorldMemory,
    danger_cells: set[Point],
    turn_no: int,
    max_dist: int = 80,
    allow_unknown: bool = True,
    danger_steps: int = 5,
    avoid_stop: Point | None = None,
    domain: set[Point] | None = None,
    unknown_goal_only: bool = False,
) -> list[Point] | None:
    """Быстрый BFS до ближайшей клетки из goals. Возвращает список шагов (без start)."""
    if start in goals:
        return []

    queue = deque([start])
    parent: dict[Point, Point | None] = {start: None}
    dist: dict[Point, int] = {start: 0}

    while queue:
        cur = queue.popleft()
        d = dist[cur]
        if d >= max_dist:
            continue

        cx, cy = cur
        for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
            nxt = (nx, ny)
            if nxt in parent or (domain is not None and nxt not in domain):
                continue
            if nxt in memory.walls or (cur, nxt) in memory.blocked_spawn_entries:
                continue
            if memory.is_trap_dangerous(nxt, turn_no):
                continue
            if nxt in danger_cells and d < danger_steps:
                continue
            if nxt == avoid_stop and d + 1 == danger_steps:
                continue
            known = nxt in memory.walkable or (unknown_goal_only and nxt in memory.visited_positions)
            if not known and (not allow_unknown or (unknown_goal_only and nxt not in goals)):
                continue

            parent[nxt] = cur
            dist[nxt] = d + 1
            if nxt in goals and (nxt != avoid_stop or d + 1 > danger_steps):
                path = []
                p: Point | None = nxt
                while p is not None and p != start:
                    path.append(p)
                    p = parent[p]
                path.reverse()
                return path
            if known or not unknown_goal_only:
                queue.append(nxt)

    return None


def scout_route(
    start: Point, goals: set[Point], center: Point, memory: WorldMemory,
    danger: set[Point], turn_no: int, speed: int, avoid_stop: Point | None,
    *, domain: set[Point] | None = None, other_route: set[Point] | None = None,
    prefer_checked: bool = False,
) -> list[Point] | None:
    """Выбирает маршрут вглубь лабиринта по разведанным проходам."""
    queue = deque([(start, 0)])
    parent: dict[Point, Point | None] = {start: None}
    overlap = {start: 0}
    unchecked_at: dict[Point, int | None] = {start: None}
    other_route = other_route or set()
    best: Point | None = None
    best_cost = float("inf")
    while queue:
        (x, y), steps = queue.popleft()
        if steps >= 60:
            continue
        current = (x, y)
        for point in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if point in parent or (domain is not None and point not in domain):
                continue
            if point in memory.walls or (current, point) in memory.blocked_spawn_entries:
                continue
            if memory.is_trap_dangerous(point, turn_no) or (steps < speed and point in danger):
                continue
            next_steps = steps + 1
            if point == avoid_stop and next_steps == speed:
                continue
            if point not in memory.walkable and point not in goals:
                continue
            parent[point] = current
            overlap[point] = overlap[current] + (point in other_route)
            if prefer_checked:
                unchecked_at[point] = unchecked_at[current] or (
                    next_steps if point not in memory.visited_positions else None
                )
            if point in goals and (point != avoid_stop or next_steps > speed):
                cost = dist(point, center) + 0.25 * next_steps + 1.5 * overlap[point]
                if prefer_checked:
                    cost -= 1.25 * min(speed, unchecked_at[point] or next_steps)
                if cost < best_cost:
                    best, best_cost = point, cost
            if point in memory.walkable:
                queue.append((point, next_steps))
    if best is None:
        return None
    path: list[Point] = []
    while best is not None and best != start:
        path.append(best)
        best = parent[best]
    return path[::-1]


def verified_carrier_route(
    pos: Point, center: Point, exact_exit: Point | None, has_center_hint: bool,
    memory: WorldMemory, danger: set[Point], turn_no: int, speed: int, avoid_stop: Point | None,
) -> list[Point] | None:
    verified = memory.visited_positions
    if exact_exit is not None and exact_exit in verified and pos != exact_exit:
        direct = bfs_path(
            pos, {exact_exit}, memory, danger, turn_no, max_dist=150,
            danger_steps=speed, avoid_stop=avoid_stop, domain=verified,
        )
        if direct:
            return direct
    if not has_center_hint:
        return None
    radius = dist(pos, center)
    forward = {
        point for point in verified
        if dist(point, center) <= radius - 2
        and not memory.is_trap_dangerous(point, turn_no)
    }
    for goals in (forward & memory.scout_passages, forward):
        if goals:
            path = scout_route(
                pos, goals, center, memory, danger, turn_no, speed, avoid_stop, domain=verified,
            )
            if path:
                return path
    return None


def staging_route(
    mid: str, pos: Point, memory: WorldMemory, danger: set[Point],
    turn_no: int, speed: int, avoid_stop: Point | None,
) -> list[Point] | None:
    """Меняет безопасный участок ожидания при остановке или петле в проверенных проходах."""
    tried = memory.tried_staging.setdefault(mid, set())
    previous = memory.staging_targets.get(mid)
    if previous is not None:
        if previous != pos:
            path = bfs_path(
                pos, {previous}, memory, danger, turn_no, max_dist=40,
                danger_steps=speed, avoid_stop=avoid_stop, domain=memory.visited_positions,
            )
            if path:
                return path
        tried.add(previous)
        memory.staging_targets.pop(mid, None)
    recent = memory.recent_positions.get(mid, ())
    if not memory.is_looping(mid):
        return None
    candidates = {
        point for point in memory.visited_positions
        if 3 <= manhattan(point, pos) <= 20 and point not in tried and point not in recent
    }
    for goals in (candidates & memory.scout_passages, candidates):
        if goals:
            path = bfs_path(
                pos, goals, memory, danger, turn_no, max_dist=40,
                danger_steps=speed, avoid_stop=avoid_stop, domain=memory.visited_positions,
            )
            if path:
                memory.staging_targets[mid] = path[-1]
                return path
    return None


def visible_inward_route(
    pos: Point, center: Point, memory: WorldMemory, danger: set[Point],
    turn_no: int, speed: int, blocked_stops: set[Point], avoid_stop: Point | None,
) -> list[Point] | None:
    radius = manhattan(pos, center)
    known = memory.walkable | memory.visited_positions
    candidates = set()
    for dx in range(-speed, speed + 1):
        reach = speed - abs(dx)
        for dy in range(-reach, reach + 1):
            point = (pos[0] + dx, pos[1] + dy)
            if point in known and point not in blocked_stops and manhattan(point, center) <= radius - 2:
                candidates.add(point)
    if not candidates:
        return None
    strong = {point for point in candidates if manhattan(point, center) <= radius - min(4, speed)}
    for goals in (strong, candidates - strong):
        if goals:
            route = bfs_path(
                pos, goals, memory, danger, turn_no, max_dist=speed,
                danger_steps=speed, avoid_stop=avoid_stop,
                allow_unknown=False, unknown_goal_only=True,
            )
            if route:
                return route
    return None


def safe_move_prefix(
    path: list[Point], speed: int, scout: bool, memory: WorldMemory,
    danger: set[Point], turn_no: int,
) -> list[Point]:
    planned = []
    for point in path[:speed]:
        if point in danger or memory.is_trap_dangerous(point, turn_no):
            break
        planned.append(point)
        if scout and point not in memory.visited_positions:
            break
    return planned


def try_dash_attack(
    mouse: dict,
    enemies: list[dict],
    memory: WorldMemory,
    danger_cells: set[Point],
    turn_no: int,
    *, reserved_stops: set[Point] | None = None, tactical: bool = False,
) -> dict | None:
    """Проверяет, может ли мышь выполнить выгодный атакующий рывок."""
    if mouse.get("dashCooldown", 0) > 0:
        return None

    mid = mouse["id"]
    mpos = tuple(mouse["position"])
    facing = mouse["facing"]
    dirs = get_dir_vectors(memory.y_up_sign)
    fv = dirs[facing]
    cheese_count = mouse.get("pocket", {}).get("cheese", 0)

    best_cmd = None
    best_score = -1.0

    for en in enemies:
        if mid not in en.get("seenBy", []):
            continue
        if en.get("immunityTurns", 0) > 0:
            continue

        epos = tuple(en["position"])
        # Клетка, на которой мышь остановится перед ударом, чтобы голова (facing) смотрела на врага
        stop_cell = (epos[0] - fv[0], epos[1] - fv[1])
        if stop_cell in memory.walls:
            continue
        if reserved_stops is not None and (
            stop_cell in reserved_stops
            or stop_cell in danger_cells
            or memory.is_trap_dangerous(stop_cell, turn_no)
        ):
            continue

        # Оценка выгодности удара
        en_coins = en.get("pocket", {}).get("coins", 0)
        en_hp = en.get("hp", 100)
        has_armor = en.get("equipment", {}).get("armor", 0) > 0

        # Если стоим уже впритык
        if mpos == stop_cell:
            score = 50.0 + en_coins * 20.0 + (40.0 if not has_armor and en_hp <= 50 else 0.0)
            if score > best_score:
                best_score = score
                best_cmd = {"id": mid, "target": en["id"], "path": [list(epos)]}
            continue

        boots = 2 if tactical and mouse.get("equipment", {}).get("boots") else 0
        max_range = (config.DASH_BOOST_RANGE if cheese_count > 0 else config.DASH_RANGE) + boots
        if manhattan(mpos, stop_cell) > max_range:
            continue

        path = bfs_path(
            mpos,
            {stop_cell},
            memory,
            danger_cells,
            turn_no,
            max_dist=max_range,
            allow_unknown=False,
            danger_steps=max_range,
            domain=memory.visited_positions if reserved_stops is not None else None,
        )
        if path is None or len(path) > max_range:
            continue

        # Готовый рывок цели может сместить её до удара. Короткий удар остаётся доступен.
        if reserved_stops is not None and en.get("dashCooldown") == 0 and len(path) > 2:
            continue
        need_boost = len(path) > config.DASH_RANGE + boots
        if need_boost and cheese_count <= 0:
            continue

        # Не тратим сыр на рывок, если враг в броне и без монет
        if need_boost and has_armor and en_coins < 2:
            continue

        score = 30.0 + en_coins * 20.0 - len(path) - (15.0 if need_boost else 0.0)
        if not has_armor and en_hp <= 50:
            score += 35.0

        if score > best_score:
            best_score = score
            cmd = {
                "id": mid,
                "target": en["id"],
                "path": [list(p) for p in path] + [list(epos)],
            }
            if need_boost:
                cmd["boost"] = True
            best_cmd = cmd

    return best_cmd


def approaching_threat(mouse: dict, enemies: list[dict], memory: WorldMemory) -> Point | None:
    """Проверяет лично видимого противника с готовым рывком."""
    if mouse.get("immunityTurns", 0):
        return None
    pos = tuple(mouse["position"])
    directions = get_dir_vectors(memory.y_up_sign)
    threats = []
    for enemy in enemies:
        if enemy.get("dashCooldown") != 0 or mouse["id"] not in enemy.get("seenBy", []):
            continue
        direction = directions.get(enemy.get("facing"))
        if direction is None:
            continue
        target = tuple(enemy["position"])
        distance = manhattan(pos, target)
        previous = memory.previous_enemy_positions.get(enemy["id"])
        approaching = previous is not None and manhattan(pos, previous) > distance
        if distance > 3 and not approaching:
            continue
        vx, vy = direction
        if (pos[0] - target[0]) * vx + (pos[1] - target[1]) * vy <= 0:
            continue
        stop = (pos[0] - vx, pos[1] - vy)
        if stop in memory.walls:
            continue
        limit = config.DASH_BOOST_RANGE if enemy.get("pocket", {}).get("cheese") else config.DASH_RANGE
        limit += 2 if enemy.get("equipment", {}).get("boots") else 0
        if manhattan(target, stop) <= limit:
            threats.append((distance, target))
    return min(threats)[1] if threats else None


def needs_heal(mouse: dict, next_ball_cells: set[Point]) -> bool:
    hp = mouse.get("hp", 100)
    maximum = mouse.get("maxHp") or 100
    return bool(mouse.get("pocket", {}).get("cheese")) and (
        hp * 2 <= maximum or (hp * 4 <= 3 * maximum and tuple(mouse["position"]) in next_ball_cells)
    )


class Strike(NamedTuple):
    value: int
    mid: str
    stop: Point
    damage: int
    immune: bool
    order: dict


def squad_attacks(mice, enemies, memory, danger, next_ball, turn_no, zone, guarded):
    """Plan simultaneous hits, sharing a target only from distinct landing cells."""
    if not enemies:
        return {}
    occupied = {tuple(m["position"]) for m in mice + enemies}
    directions = get_dir_vectors(memory.y_up_sign)
    options = {}
    for enemy in enemies:
        if enemy.get("immunityTurns", 0) > 0:
            continue
        target = tuple(enemy["position"])
        for mouse in mice:
            mid = mouse["id"]
            pos = tuple(mouse["position"])
            if (mid not in enemy.get("seenBy", ()) or mouse.get("dashCooldown", 0) > 0
                    or pos in danger or memory.is_trap_dangerous(pos, turn_no)
                    or needs_heal(mouse, next_ball) or pos in zone):
                continue
            # Do not pull a carrier away from an imminent evacuation.
            cargo = bool(mouse.get("pocket", {}).get("coins"))
            if zone and manhattan(pos, memory.arena_center) <= 25:
                continue
            dx, dy = directions[mouse["facing"]]
            stop = (target[0] - dx, target[1] - dy)
            if (stop != pos and stop in occupied) or stop in next_ball or stop in zone:
                continue
            order = try_dash_attack(
                mouse, [enemy], memory, danger, turn_no,
                reserved_stops=occupied - {pos} if guarded else None, tactical=True,
            )
            if not order:
                continue
            steps = len(order["path"]) - 1
            if cargo and (steps > 2 or any(tuple(p) not in memory.visited_positions
                                           for p in order["path"][:-1])):
                continue
            facing = directions.get(enemy.get("facing"))
            damage = 50 if facing == (dx, dy) else 20 if facing == (-dx, -dy) else 30
            immune = bool(mouse.get("immunityTurns"))
            # Keep the last cheese for recovery on a wounded mouse.
            if order.get("boost") and mouse["pocket"]["cheese"] == 1 and mouse.get("hp", 100) < 100:
                continue
            moving = enemy.get("dashCooldown") == 0
            value = damage - steps - 12 * bool(order.get("boost")) - 10 * immune
            if moving and steps > 2:
                value -= 12
            if cargo:
                value -= 8
            options.setdefault(enemy["id"], []).append(
                Strike(value, mid, stop, damage, immune, order)
            )

    attacks = {}
    taken = set()
    for _ in mice:
        best_score = 0
        best = []
        for enemy in enemies:
            choices = options.get(enemy["id"], ())
            if not choices:
                continue
            hp = enemy.get("hp", 100)
            armored = bool(enemy.get("equipment", {}).get("armor"))
            used = set()
            hits = []
            total = 0
            for value, mid, stop, damage, immune, order in sorted(choices, reverse=True):
                if mid in attacks or stop in taken or stop in used:
                    continue
                used.add(stop)
                hits.append(Strike(value, mid, stop, damage, immune, order))
                total += damage
                # Armor can absorb any one simultaneous strike.
                effective = total - (max(h.damage for h in hits) if armored else 0)
                if effective >= hp:
                    break
            if not hits:
                continue
            lethal = effective >= hp
            if not lethal:
                hits = [hit for hit in hits if not hit.immune and hit.value > 0]
                if not hits or (armored and len(hits) < 2):
                    continue
            score = sum(hit.value for hit in hits) + 100 * lethal + 8 * (len(hits) - 1)
            if score > best_score:
                best_score, best = score, hits
        if not best:
            break
        for _, mid, stop, _, _, order in best:
            attacks[mid] = order
            taken.add(stop)
        options.pop(best[0].order["target"])
    return attacks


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


class BotStrategy:
    """Основная стратегия отряда: разведка, сбор монет/экипировки, эвакуация и бой."""

    def __init__(self, memory: WorldMemory, *, flags=()) -> None:
        self.memory = memory
        self.flags = frozenset(flags)

    def assign_roles(self, mice: list[dict], center: Point) -> None:
        by_id = {mouse["id"]: mouse for mouse in mice}
        scout_count = min(2, max(0, len(mice) - 1))
        def is_available(mouse: dict) -> bool:
            return mouse["id"] != self.memory.carrier_id and not mouse.get("pocket", {}).get("coins")

        retained = [
            mid for mid in self.memory.scout_ids if mid in by_id and is_available(by_id[mid])
        ]
        candidates = sorted(
            (mouse for mouse in mice if is_available(mouse) and mouse["id"] not in retained),
            key=lambda mouse: (
                mouse.get("speed", 5), mouse.get("hp", 100),
                -dist(mouse["position"], center), bool(mouse.get("equipment", {}).get("cap")), mouse["id"],
            ),
            reverse=True,
        )
        self.memory.scout_ids = tuple((retained + [mouse["id"] for mouse in candidates])[:scout_count])

        # Носильщик остаётся постоянным, пока жив. При замене приоритет у мыши с монетами.
        carrier = by_id.get(self.memory.carrier_id)
        if carrier is None or not carrier.get("pocket", {}).get("coins"):
            eligible = [mouse for mouse in mice if mouse["id"] not in self.memory.scout_ids]
            carrier = max(
                eligible,
                key=lambda mouse: (
                    0 < mouse.get("pocket", {}).get("coins", 0) <= 2,
                    mouse.get("pocket", {}).get("coins", 0),
                    mouse.get("hp", 100),
                    -dist(mouse["position"], center),
                    mouse["id"],
                ),
                default=None,
            )
            self.memory.carrier_id = carrier["id"] if carrier else None

    def decide_turn(self, arena: dict, *, trace: dict | None = None) -> dict:
        self.memory.update(arena, track_traps="DATS_TRAP_MEMORY" in self.flags)

        round_id = arena["roundId"]
        turn_no = arena["turnNo"]
        mice = arena.get("mice", [])
        enemies = arena.get("enemy", [])
        traps = arena.get("traps", [])

        danger_cells = predict_ball_danger_cells(traps, self.memory.y_up_sign, self.memory.walls)
        danger_cells.update(hidden_ball_danger_cells(traps, self.memory, turn_no))
        next_ball_cells = predict_ball_danger_cells(traps, self.memory.y_up_sign, self.memory.walls, next_turn=True)
        if "DATS_TRAP_MEMORY" in self.flags:
            # Avoid stopping on a trap just before it reopens under the mouse.
            danger_cells.update(p for p, t in self.memory.traps_reactivate_at.items() if t == turn_no + 1)
        center = self.memory.get_estimated_center()
        exact_exit = config.EXIT_OVERRIDE or self.memory.confirmed_exit
        has_center_hint = exact_exit is not None or self.memory.spawn_based_center is not None or config.CENTER_HINT is not None
        zone = set()
        if "DATS_EXIT_ZONE" in self.flags and self.memory.arena_center:
            center = self.memory.arena_center
            has_center_hint = True
            exact_exit = None  # A zone is not a reported evacuation event.
            zone = {(center[0] + x, center[1] + y)
                    for x in range(-2, 3) for y in range(-2, 3)}
        self.assign_roles(mice, center)
        turns_left = max(1, config.TOTAL_TURNS - turn_no)
        checked_navigation = "DATS_NAV_KNOWN" in self.flags

        commands: list[dict] = []
        claimed_targets: set[Point] = set()
        reserved_end_cells = zone & {tuple(m["position"]) for m in mice + enemies}
        claimed_zone = set()
        guard = "DATS_CARRIER_GUARD" in self.flags
        cargo = next((tuple(m["position"]) for m in mice
                      if m["id"] == self.memory.carrier_id and m.get("pocket", {}).get("coins")), None)
        occupied_now = {tuple(m["position"]) for m in mice + enemies}
        cover_needed = guard and cargo is not None and any(
            manhattan(cargo, tuple(e["position"])) <= 5 for e in enemies
        )
        frontier_cells = None
        scout_targets: set[Point] = set()
        scout_passage_plan: set[Point] = set()

        def record(mid, role, branch, goal=None, reason=None):
            if trace is not None:
                trace[mid] = {"role": role, "branch": branch, "target": goal, "reason": reason}

        coordinated = "DATS_SQUAD_COMBAT" in self.flags
        attacks = squad_attacks(
            mice, enemies, self.memory, danger_cells, next_ball_cells, turn_no, zone,
            "DATS_GUARD_DASH" in self.flags,
        ) if coordinated else {}
        for m in mice:
            attack = attacks.get(m["id"])
            if attack:
                end = attack["path"][-2] if len(attack["path"]) > 1 else m["position"]
                reserved_end_cells.add(tuple(end))

        formation = "DATS_FORMATION" in self.flags and len(mice) > 1
        leaders = group_leaders(mice, self.memory) if formation else {}
        positions = {m["id"]: tuple(m["position"]) for m in mice}
        if formation:
            # Only group leaders open new exploration corridors at full speed.
            reserved_end_cells.update(positions.values())
        supplies = supply_routes(
            mice, arena, self.memory, danger_cells, next_ball_cells,
            reserved_end_cells | occupied_now, attacks, zone,
        ) if "DATS_SUPPLIES" in self.flags else {}
        for route in supplies.values():
            claimed_targets.add(route[-1])
            reserved_end_cells.add(route[-1])

        reconnect = reconnect_carrier(
            mice, cargo, self.memory, danger_cells, turn_no,
            set(attacks) | set(supplies) | {m["id"] for m in mice if needs_heal(m, next_ball_cells)},
        ) if "DATS_RECONNECT" in self.flags else {}
        ordered_mice = sorted(
            mice,
            key=lambda mouse: (
                leaders.get(mouse["id"]) == mouse["id"],
                mouse["id"] == self.memory.carrier_id and bool(mouse.get("pocket", {}).get("coins")),
                mouse["id"] in self.memory.scout_ids,
                mouse["id"] in self.memory.scout_ids and bool(mouse.get("equipment", {}).get("cap")),
            ),
            reverse=True,
        )
        for mouse in ordered_mice:
            mid = mouse["id"]
            scout = mid in self.memory.scout_ids
            carrier = mid == self.memory.carrier_id
            role = "scout" if scout else "carrier" if carrier else "collector"
            pos = tuple(mouse["position"])
            speed = mouse.get("speed", 5)
            avoid_stop = self.memory.last_collision_destinations.get(mid)
            hp = mouse.get("hp", 100)
            pocket = mouse.get("pocket", {})
            coins = pocket.get("coins", 0)
            loaded_carrier = carrier and coins > 0
            cheese = pocket.get("cheese", 0)
            equip = mouse.get("equipment", {})

            coins_cap = config.BASE_COINS_CAP + (config.BELT_BONUS if equip.get("belt", 0) else 0)
            cheese_cap = config.BASE_CHEESE_CAP + (config.BELT_BONUS if equip.get("belt", 0) else 0)

            start_safe = pos not in danger_cells and not self.memory.is_trap_dangerous(pos, turn_no)
            max_hp = mouse.get("maxHp") or 100
            if not start_safe:
                domain = self.memory.visited_positions if loaded_carrier else self.memory.walkable
                adjacent = {
                    cell for cell in domain if cell != pos
                    and manhattan(pos, cell) <= speed and cell not in danger_cells
                }
                escape = bfs_path(
                    pos, adjacent, self.memory, danger_cells, turn_no, max_dist=speed,
                    danger_steps=speed, avoid_stop=avoid_stop, domain=domain,
                )
                if escape:
                    escape = safe_move_prefix(escape, speed, scout, self.memory, danger_cells, turn_no)
                    while escape and escape[-1] in reserved_end_cells:
                        escape.pop()
                    if escape:
                        commands.append({"id": mid, "path": [list(cell) for cell in escape]})
                        record(mid, role, "escape_hazard", escape[-1])
                        reserved_end_cells.add(escape[-1])
                        continue

            # Лечение на безопасной клетке, в том числе перед следующим проходом шара.
            if start_safe and needs_heal(mouse, next_ball_cells):
                commands.append({"id": mid, "heal": 1})
                record(mid, role, "heal", pos)
                reserved_end_cells.add(pos)
                continue

            if zone and start_safe and manhattan(pos, center) <= 25:
                if pos in zone:
                    commands.append({"id": mid, "facing": mouse["facing"]})
                    record(mid, role, "hold_zone", pos)
                    continue
                free = zone - reserved_end_cells - claimed_zone - self.memory.walls
                # Only the landing cell may be new for a loaded mouse.
                domain = self.memory.visited_positions if coins else self.memory.walkable
                route = bfs_path(
                    pos, free, self.memory, danger_cells, turn_no, max_dist=50,
                    domain=(domain - zone) | free, danger_steps=speed, avoid_stop=avoid_stop,
                ) if free else None
                if route:
                    steps = safe_move_prefix(route, speed, scout, self.memory, danger_cells, turn_no)
                    while steps and (steps[-1] in reserved_end_cells or steps[-1] == avoid_stop):
                        steps.pop()
                    if steps:
                        claimed_zone.add(route[-1])
                        reserved_end_cells.add(steps[-1])
                        commands.append({"id": mid, "path": [list(p) for p in steps]})
                        record(mid, role, "evacuate_zone", route[-1])
                        continue

            if mid in attacks:
                commands.append(attacks[mid])
                record(mid, role, "squad_attack", attacks[mid]["target"])
                continue

            if start_safe and "DATS_FACE_THREAT" in self.flags:
                threat = approaching_threat(mouse, enemies, self.memory)
                if threat is not None:
                    dx, dy = threat[0] - pos[0], threat[1] - pos[1]
                    if abs(dx) >= abs(dy):
                        face = "right" if dx > 0 else "left"
                    else:
                        face = "up" if dy * self.memory.y_up_sign > 0 else "down"
                    if face != mouse.get("facing"):
                        commands.append({"id": mid, "facing": face})
                        record(mid, role, "face_approaching_enemy", threat)
                        reserved_end_cells.add(pos)
                        continue

            # 2. Атакующий рывок по выгодному врагу
            if not coordinated and start_safe and not scout and not loaded_carrier:
                blocked_stops = None
                if "DATS_GUARD_DASH" in self.flags:
                    occupied = {
                        tuple(other["position"]) for other in (*mice, *enemies)
                        if other["id"] != mid
                    }
                    blocked_stops = reserved_end_cells | occupied
                dash_cmd = try_dash_attack(
                    mouse, enemies, self.memory, danger_cells, turn_no, reserved_stops=blocked_stops,
                )
                if dash_cmd and zone and len(dash_cmd["path"]) > 1:
                    if tuple(dash_cmd["path"][-2]) in zone & reserved_end_cells:
                        dash_cmd = None
                if dash_cmd is not None:
                    commands.append(dash_cmd)
                    if blocked_stops is not None or zone:
                        end = tuple(dash_cmd["path"][-2]) if len(dash_cmd["path"]) > 1 else pos
                        reserved_end_cells.add(end)
                    record(mid, role, "attack", dash_cmd["target"])
                    continue

            # 3. Если рядом опасный враг с готовым рывком — повернуться к нему лицом (защита от 50 HP в спину)
            if start_safe and coins >= 3 and not carrier and not scout:
                near_threat = None
                for en in enemies:
                    if en.get("dashCooldown", 0) == 0 and manhattan(pos, tuple(en["position"])) <= 3:
                        near_threat = tuple(en["position"])
                        break
                if near_threat is not None:
                    dx = near_threat[0] - pos[0]
                    dy = near_threat[1] - pos[1]
                    up_y = self.memory.y_up_sign
                    if abs(dx) >= abs(dy):
                        face = "right" if dx > 0 else "left"
                    else:
                        face = "up" if dy * up_y > 0 else "down"
                    if face != mouse.get("facing"):
                        commands.append({"id": mid, "facing": face})
                        record(mid, role, "face_threat", near_threat)
                        reserved_end_cells.add(pos)
                        continue

            # 4. Выбор цели движения: эвакуация или сбор добычи
            dist_to_center = manhattan(pos, center)
            must_evacuate = (
                (carrier and coins >= 1)
                or coins >= coins_cap
                or (exact_exit is not None and coins >= 3 and dist_to_center <= 25)
                or (coins > 0 and turns_left <= (dist_to_center // max(1, speed)) + 25)
            )

            path: list[Point] | None = None
            branch, reason = "explore", "no_safe_frontier"
            solo_probe = loaded_carrier and len(mice) == 1 and "DATS_SOLO_CARRIER_PROBE" in self.flags
            group_loop_guard = loaded_carrier and len(mice) > 1 and "DATS_CARRIER_LOOP_GUARD" in self.flags
            loop_stops = self.memory.repeated_stops(mid, turn_no) if start_safe and (solo_probe or group_loop_guard) else set()
            if mid in reconnect:
                path, branch = reconnect[mid], "reconnect"
            if mid in supplies:
                supply = supplies[mid]
                reserved_end_cells.discard(supply[-1])
                path, branch = supply, "supply"
            follower = formation and leaders[mid] != mid
            anchor = pos
            if formation and start_safe and not loaded_carrier and not must_evacuate:
                leader_id = leaders[mid]
                anchor = positions[leader_id]
                for action in commands:
                    if action["id"] == leader_id and action.get("path"):
                        route = action["path"][:-1] if "target" in action else action["path"]
                        if route:
                            anchor = tuple(route[-1])
                        break
                threats = [
                    tuple(e["position"]) for e in enemies
                    if mid in e.get("seenBy", ()) and manhattan(e["position"], pos) <= 6
                    and e.get("dashCooldown", 0) <= 1
                ]
                retreat = threats if (mouse.get("dashCooldown", 0) > 0 or hp <= 50) and not mouse.get("immunityTurns") else []
                if retreat or (not path and follower and manhattan(pos, anchor) > 2):
                    support = support_route(
                        mouse, anchor, self.memory, danger_cells, turn_no,
                        occupied_now | reserved_end_cells | next_ball_cells | {avoid_stop}, retreat,
                    )
                    if support:
                        path = support
                        branch = "retreat" if retreat else "regroup"
            if (path is None and start_safe and enemies and not must_evacuate
                    and "DATS_INTERCEPT" in self.flags):
                path = intercept_route(
                    mouse, mice, enemies, arena.get("size"), self.memory, turn_no, danger_cells,
                    reserved_end_cells | occupied_now | next_ball_cells | {avoid_stop},
                )
                if path:
                    branch = "intercept"
            if path is None and guard and start_safe and (loaded_carrier or (
                cover_needed and not scout and not coins and hp >= 75
            )):
                verified = self.memory.visited_positions - occupied_now - reserved_end_cells - zone
                goals = set()
                if loaded_carrier:
                    for kind, key in (("armor", "armors"), ("cap", "caps")):
                        if not equip.get(kind):
                            goals.update(tuple(p) for p in arena.get(key, []))
                    goals = {p for p in goals if not has_center_hint or dist(p, center) <= dist(pos, center)}
                elif manhattan(pos, cargo) > 2:
                    goals = {(cargo[0] + dx, cargo[1] + dy)
                             for dx in range(-2, 3) for dy in range(-2, 3)
                             if abs(dx) + abs(dy) == 2}
                else:
                    cover_needed = False
                if goals & verified:
                    path = bfs_path(pos, goals & verified, self.memory, danger_cells, turn_no,
                                    max_dist=min(speed, 3) if loaded_carrier else speed,
                                    danger_steps=speed, avoid_stop=avoid_stop, domain=verified)
                    if path:
                        branch = "carrier_gear" if loaded_carrier else "cover_carrier"
                        if not loaded_carrier:
                            cover_needed = False
            if path is None and not loaded_carrier and not scout and (
                self.memory.is_looping(mid) or mid in self.memory.staging_targets
            ):
                path = staging_route(mid, pos, self.memory, danger_cells, turn_no, speed, avoid_stop)
                if path:
                    branch = "staging"
                if not path and start_safe:
                    look = self.memory.inspect_new_direction(mid, pos, mouse["facing"])
                    if look:
                        commands.append({"id": mid, "facing": look})
                        record(mid, role, "inspect", look)
                        reserved_end_cells.add(pos)
                        continue
            if loaded_carrier and path is None:
                branch = "verified_carrier"
                path = verified_carrier_route(
                    pos, center, exact_exit, has_center_hint, self.memory, danger_cells, turn_no, speed, avoid_stop,
                )
                detour = None
                if path and path[min(speed, len(path)) - 1] in loop_stops:
                    detour, path = path, None
                if group_loop_guard and loop_stops and not path:
                    verified = self.memory.visited_positions
                    nearby = {
                        point for point in verified
                        if 2 <= manhattan(pos, point) <= speed
                        and point not in loop_stops and point not in reserved_end_cells
                        and point not in occupied_now and point not in next_ball_cells
                        and point not in self.memory.recent_positions[mid]
                    }
                    inward = {point for point in nearby if manhattan(point, center) < dist_to_center}
                    for goals in (inward, nearby - inward):
                        if goals:
                            path = bfs_path(pos, goals, self.memory, danger_cells, turn_no,
                                            max_dist=speed, danger_steps=speed,
                                            avoid_stop=avoid_stop, domain=verified)
                            if path:
                                branch = "carrier_loop_detour"
                                break
                if not path and solo_probe:
                    verified = self.memory.visited_positions
                    goals = set()
                    for x, y in verified | {pos}:
                        goals.update(((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)))
                    goals -= verified | {pos, avoid_stop} | self.memory.walls | occupied_now
                    goals -= next_ball_cells | loop_stops
                    seen_goals = goals & self.memory.walkable
                    for candidates in (seen_goals, goals - seen_goals):
                        if not candidates:
                            continue
                        path = bfs_path(
                            pos, candidates, self.memory, danger_cells, turn_no,
                            max_dist=40, danger_steps=speed, avoid_stop=avoid_stop,
                            domain=verified | candidates, unknown_goal_only=True,
                        )
                        if path:
                            branch = "solo_carrier_probe"
                            break
                if not path and detour:
                    path = detour
                    branch = "carrier_loop_detour"
                if not path:
                    path = staging_route(mid, pos, self.memory, danger_cells, turn_no, speed, avoid_stop)
                    if path:
                        branch = "staging"
                if not path:
                    record(mid, role, branch, exact_exit, "no_verified_route")
                    reserved_end_cells.add(pos)
                    continue
            elif path is None and must_evacuate and exact_exit is not None and 0 < dist_to_center <= 150:
                branch = "evacuate"
                path = bfs_path(
                    pos, {center}, self.memory, danger_cells, turn_no,
                    max_dist=150, danger_steps=speed, avoid_stop=avoid_stop,
                    unknown_goal_only=checked_navigation,
                )

            if path is None and not scout and not must_evacuate:
                # Носильщик сперва ищет монету. Остальные мыши также собирают экипировку.
                targets: set[Point] = set()
                if coins < coins_cap:
                    targets.update(self.memory.known_coins.keys())
                for bpos, bag in self.memory.known_bags.items():
                    if (coins < coins_cap and bag.get("coins", 0) > 0) or bag.get("boots") or bag.get("armor"):
                        targets.add(bpos)
                if not equip.get("boots"):
                    targets.update(self.memory.known_equip["boots"])
                if not equip.get("armor"):
                    targets.update(self.memory.known_equip["armor"])
                if not equip.get("belt"):
                    targets.update(self.memory.known_equip["belt"])
                if not equip.get("cap"):
                    targets.update(self.memory.known_equip["cap"])
                if cheese < cheese_cap:
                    targets.update(self.memory.known_cheese.keys())

                # Исключаем уже занятые другими нашими мышами цели
                unclaimed_coins = self.memory.known_coins.keys() - claimed_targets
                available_targets = (unclaimed_coins or targets - claimed_targets) if carrier else targets - claimed_targets
                if available_targets:
                    branch = "loot"
                    path = bfs_path(
                        pos, available_targets, self.memory, danger_cells, turn_no, max_dist=50,
                        danger_steps=speed, avoid_stop=avoid_stop, unknown_goal_only=checked_navigation,
                    )
                    if path:
                        claimed_targets.add(path[-1])

            # 5. Если видимых целей нет — идём к границе тумана войны (или к центру)
            if path is None:
                branch = "explore"
                if frontier_cells is None:
                    frontier_cells = {
                        p for x, y in self.memory.walkable
                        for p in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                        if p not in self.memory.walkable and p not in self.memory.walls
                    }
                frontier = frontier_cells - claimed_targets
                if not frontier:
                    reason = "no_frontier"
                avoid_area = self.memory.avoid_scout_area(mid, turn_no) if scout else None
                if avoid_area is not None:
                    for radius in (6, 2, 0):
                        alternative = {cell for cell in frontier if manhattan(cell, avoid_area) > radius}
                        if alternative:
                            frontier = alternative
                            break
                    else:
                        frontier.discard(avoid_area)

                if (scout or must_evacuate) and has_center_hint and exact_exit is None and dist_to_center <= 16:
                    probes = {
                        point for point in self.memory.walkable | frontier
                        if manhattan(point, center) <= 6
                        and point not in self.memory.visited_positions
                        and point not in claimed_targets
                        and (avoid_area is None or manhattan(point, avoid_area) > 2)
                    }
                    path = scout_route(
                        pos, probes, center, self.memory, danger_cells, turn_no, speed, avoid_stop,
                        other_route=scout_passage_plan if scout else None, prefer_checked=checked_navigation and scout,
                    )

                if path is None and scout:
                    separated = {
                        cell for cell in frontier if all(manhattan(cell, target) >= 8 for target in scout_targets)
                    }
                    scout_center = center if has_center_hint else pos
                    if scout_targets and separated:
                        path = scout_route(
                            pos, separated, scout_center, self.memory, danger_cells, turn_no, speed, avoid_stop,
                            other_route=scout_passage_plan, prefer_checked=checked_navigation,
                        )
                    if path is None and frontier:
                        path = scout_route(
                            pos, frontier, scout_center, self.memory, danger_cells, turn_no, speed, avoid_stop,
                            other_route=scout_passage_plan, prefer_checked=checked_navigation,
                        )
                if path is None and must_evacuate and has_center_hint:
                    path = scout_route(pos, frontier, center, self.memory, danger_cells, turn_no, speed, avoid_stop)
                if path is None and frontier:
                    if has_center_hint:
                        inward = {point for point in frontier if manhattan(point, center) < dist_to_center}
                        if inward:
                            path = bfs_path(
                                pos, inward, self.memory, danger_cells, turn_no,
                                max_dist=40, danger_steps=speed, avoid_stop=avoid_stop,
                                unknown_goal_only=checked_navigation,
                            )
                    if path is None:
                        path = bfs_path(
                            pos, frontier, self.memory, danger_cells, turn_no,
                            max_dist=40, danger_steps=speed, avoid_stop=avoid_stop,
                            unknown_goal_only=checked_navigation,
                        )
                if (path and not scout and not coins and start_safe and has_center_hint
                        and "DATS_VISIBLE_ADVANCE" in self.flags
                        and any(p not in self.memory.walkable and p not in self.memory.visited_positions
                                for p in path[:speed])):
                    excluded = (reserved_end_cells | occupied_now | next_ball_cells | {avoid_stop}
                                | set(self.memory.recent_positions.get(mid, ())))
                    inward_route = visible_inward_route(
                        pos, center, self.memory, danger_cells, turn_no, speed, excluded, avoid_stop,
                    )
                    if inward_route:
                        path = inward_route
                        branch = "visible_advance"
                if path:
                    claimed_targets.add(path[-1])
                    if scout:
                        scout_targets.add(path[-1])
                        self.memory.scout_targets[mid] = path[-1]
                        scout_passage_plan.update(path[:16])

            if not path and not loaded_carrier:
                path = staging_route(mid, pos, self.memory, danger_cells, turn_no, speed, avoid_stop)
                if path:
                    branch = "staging"

            if path:
                cautious = scout or branch == "reconnect" or (formation and branch in {"explore", "visible_advance", "loot"})
                step_path = safe_move_prefix(path, speed, cautious, self.memory, danger_cells, turn_no)
                if follower and start_safe and branch in {"explore", "visible_advance"} and not must_evacuate:
                    # Keep a local fallback if a verified connection to the leader is missing.
                    if manhattan(pos, anchor) <= 6:
                        while step_path and manhattan(step_path[-1], anchor) > 6:
                            step_path.pop()
                # Избегаем коллизий конечных клеток между своими мышами
                blocked_stops = reserved_end_cells | loop_stops | {avoid_stop}
                while step_path and step_path[-1] in blocked_stops:
                    step_path.pop()
                if (formation and not step_path and start_safe and not coins
                        and branch in {"explore", "visible_advance", "staging", "loot"}):
                    alternate = alternate_step(
                        mouse, anchor if follower else None, self.memory, danger_cells,
                        blocked_stops | next_ball_cells | occupied_now, turn_no,
                    )
                    if alternate:
                        step_path = path = alternate
                        branch = "sidestep"
                if (start_safe and cheese > 0 and hp * 4 <= 3 * max_hp
                    and step_path and step_path[-1] in next_ball_cells):
                    commands.append({"id": mid, "heal": 1})
                    record(mid, role, "heal_before_ball", pos)
                    reserved_end_cells.add(pos)
                    continue
                if step_path:
                    reserved_end_cells.add(step_path[-1])
                    commands.append({"id": mid, "path": [list(p) for p in step_path]})
                    record(mid, role, branch, path[-1])
                    continue

            if path:
                reason = "no_safe_step"
            elif path == []:
                reason = "already_at_goal"
            record(mid, role, branch, path[-1] if path else None, reason)
            reserved_end_cells.add(pos)

        self.memory.remember_paths(turn_no, commands)
        return {
            "roundId": round_id,
            "turnNo": turn_no,
            "mice": commands,
        }

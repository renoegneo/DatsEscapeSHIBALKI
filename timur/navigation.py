"""Геометрия арены, опасности и поиск пути."""
from collections import deque
from math import dist

if __package__:
    from .world_state import Point, WorldMemory
else:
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
    prefer_checked: bool = False, recent_trail: set[Point] | None = None,
    previous_goal: Point | None = None, max_depth: int = 60,
    stay_inward: bool = False,
) -> list[Point] | None:
    """Выбирает маршрут вглубь лабиринта по разведанным проходам."""
    queue = deque([(start, 0)])
    parent: dict[Point, Point | None] = {start: None}
    overlap = {start: 0}
    ring = None
    if stay_inward and memory.spawn_origin and memory.arena_center:
        radius = dist(memory.spawn_origin, memory.arena_center)
        if dist(start, memory.arena_center) <= radius - 10:
            ring = radius - 8
    retraced = {start: 0}
    unchecked_at: dict[Point, int | None] = {start: None}
    other_route = other_route or set()
    best: Point | None = None
    best_cost = float("inf")
    while queue:
        (x, y), steps = queue.popleft()
        if steps >= max_depth:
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
            if recent_trail is not None:
                retraced[point] = retraced[current] + (point in recent_trail)
            if prefer_checked or recent_trail is not None:
                unchecked_at[point] = unchecked_at[current] or (
                    next_steps if point not in memory.visited_positions else None
                )
            if point in goals and (point != avoid_stop or next_steps > speed):
                shared = min(3, overlap[point]) if stay_inward else overlap[point]
                cost = dist(point, center) + 0.25 * next_steps + 1.5 * shared
                if ring is not None and dist(point, memory.arena_center) >= ring:
                    cost += 20  # Returning to the rim is allowed if all better routes close.
                if recent_trail is not None:
                    # Penalize retracing a corridor without forbidding the only way out.
                    cost += 2.0 * retraced[point]
                    first_new = unchecked_at[point]
                    if first_new is not None and first_new <= speed:
                        cost -= 6.0
                    if point == previous_goal:
                        cost -= 3.0
                elif prefer_checked:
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


def spawn_routes(mice, enemies, center, memory, danger, next_ball, turn, healing, *, together=False, fast_scout=False):
    """Choose one visible opening for the squad, then reserve distinct stops."""
    if not mice or memory.spawn_origin is None or turn >= memory.depart_until:
        return {}
    origin = memory.spawn_origin
    radius = dist(origin, center)
    depths = sorted(radius - dist(m["position"], center) for m in mice)
    clear = depths[-1] >= 18
    if together:
        clear = depths[0] >= 12 and depths[(len(depths)-1)//2] >= 16
    if clear:
        memory.depart_until = turn
        return {}

    blocked = danger | next_ball | {tuple(e["position"]) for e in enemies}
    starts = {tuple(m["position"]) for m in mice}
    available = [m for m in mice if not m.get("pocket", {}).get("coins")
                 and tuple(m["position"]) not in blocked and m["id"] not in healing
                 and not memory.is_trap_dangerous(tuple(m["position"]), turn)]
    if not available:
        return {}

    lead = min(available, key=lambda m: (m["id"] not in memory.scout_ids,
                                         dist(m["position"], center)))
    start = tuple(lead["position"])
    known = memory.walkable | memory.visited_positions
    # Sweep along the ring in one direction until an inward opening appears.
    dx, dy = origin[0] - center[0], origin[1] - center[1]
    queue = deque([(start, 0)])
    scored = []
    seen = {start}
    while queue:
        (x, y), depth = queue.popleft()
        if depth >= 20:
            continue
        for p in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)):
            if p in seen or p not in known or p in memory.walls or p in blocked:
                continue
            if ((x, y), p) in memory.blocked_spawn_entries or memory.is_trap_dangerous(p, turn):
                continue
            seen.add(p)
            queue.append((p, depth + 1))
            lateral = ((p[1]-start[1])*dx - (p[0]-start[0])*dy) / max(radius, 1)
            gain = dist(start, center) - dist(p, center)
            score = gain - 0.14 * (depth + 1) + 0.22 * lateral
            if together and gain < 0 and radius - dist(p, center) < 8:
                score -= 10
            if p not in starts and p not in memory.recent_positions.get(lead["id"], ()):
                scored.append((score, p))
    if not scored:
        return {}
    goal = max(scored)[1]
    reserved = set(starts)
    routes = {}
    for m in sorted(available, key=lambda m: (m["id"] != lead["id"], manhattan(m["position"], goal))):
        mid = m["id"]
        speed = m.get("speed", 5)
        avoid = memory.last_collision_destinations.get(mid)
        route = bfs_path(tuple(m["position"]), {goal}, memory, blocked, turn,
                         max_dist=30, danger_steps=30, allow_unknown=False, unknown_goal_only=True)
        if not route:
            continue
        if fast_scout and mid in memory.scout_ids:
            steps = scout_move_prefix(route, m, memory, blocked, turn)
        else:
            steps = safe_move_prefix(route, speed, True, memory, blocked, turn)
        while steps and (steps[-1] in reserved or steps[-1] == avoid):
            steps.pop()
        if steps:
            routes[mid] = steps
            reserved.add(steps[-1])
    return routes


def frontier_route(pos, center, memory, danger, turn_no, speed, avoid_stop, previous):
    """Route toward fog, even when reaching the next opening requires backing out."""
    known = memory.walkable | memory.visited_positions
    frontier = {
        p for x, y in known
        for p in ((x+1, y), (x-1, y), (x, y+1), (x, y-1))
        if p not in known and p not in memory.walls
    }
    if previous in frontier:
        route = bfs_path(pos, {previous}, memory, danger, turn_no, max_dist=150,
                         danger_steps=speed, avoid_stop=avoid_stop, unknown_goal_only=True)
        if route:
            return route
    if frontier:
        return scout_route(pos, frontier, center, memory, danger, turn_no, speed,
                           avoid_stop, max_depth=150)
    return None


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


def scout_move_prefix(path, mouse, memory, danger, turn_no):
    """Cross visible floor within an HP-dependent exploration budget."""
    speed = mouse.get("speed", 8)
    hp = mouse.get("hp", 100)
    maximum = mouse.get("maxHp") or 100
    if mouse.get("pocket", {}).get("coins"):
        return safe_move_prefix(path, speed, True, memory, danger, turn_no)
    if hp * 2 <= maximum:
        budget = 2
    elif mouse.get("equipment", {}).get("cap") and hp * 4 > maximum * 3:
        budget = speed
    else:
        budget = min(6, speed)
    planned = []
    for point in path[:speed]:
        if point in danger or point in memory.walls or memory.is_trap_dangerous(point, turn_no):
            break
        unvisited = point not in memory.visited_positions
        if unvisited and (point not in memory.walkable or budget <= 0):
            break
        planned.append(point)
        budget -= unvisited
    return planned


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

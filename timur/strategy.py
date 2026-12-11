from collections import deque
from math import dist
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


def predict_ball_danger_cells(traps: list[dict], y_up_sign: int | None, walls: set[Point]) -> set[Point]:
    """Предсказывает клетки, по которым прокатятся видимые шары в этом ходу (до шести клеток)."""
    dirs = get_dir_vectors(y_up_sign)
    danger: set[Point] = set()
    for t in traps:
        if t.get("type") != "ball" or not t.get("active", True):
            continue
        x, y = t["position"]
        vx, vy = dirs.get(t.get("facing", ""), (0, 0))
        danger.add((x, y))
        for _ in range(BALL_STEPS_PER_TURN):
            nx, ny = x + vx, y + vy
            if (nx, ny) in walls:
                vx, vy = -vx, -vy
                nx, ny = x + vx, y + vy
                if (nx, ny) in walls:
                    break
            x, y = nx, ny
            danger.add((x, y))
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
            if nxt in parent:
                continue
            if nxt in memory.walls or (cur, nxt) in memory.blocked_spawn_entries:
                continue
            if memory.is_trap_dangerous(nxt, turn_no):
                continue
            if nxt in danger_cells and d < danger_steps:
                continue
            if nxt == avoid_stop and d + 1 == danger_steps:
                continue
            if not allow_unknown and nxt not in memory.walkable:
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
            queue.append(nxt)

    return None


def scout_route(
    start: Point, goals: set[Point], center: Point, memory: WorldMemory,
    danger: set[Point], turn_no: int, speed: int, avoid_stop: Point | None,
) -> list[Point] | None:
    """Выбирает маршрут вглубь лабиринта по разведанным проходам."""
    queue = deque([(start, 0)])
    parent: dict[Point, Point | None] = {start: None}
    best: Point | None = None
    best_cost = float("inf")
    while queue:
        (x, y), steps = queue.popleft()
        if steps >= 60:
            continue
        current = (x, y)
        for point in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if point in parent or point in memory.walls or (current, point) in memory.blocked_spawn_entries:
                continue
            if memory.is_trap_dangerous(point, turn_no) or (steps < speed and point in danger):
                continue
            next_steps = steps + 1
            if point == avoid_stop and next_steps == speed:
                continue
            if point not in memory.walkable and point not in goals:
                continue
            parent[point] = current
            if point in goals and (point != avoid_stop or next_steps > speed):
                cost = dist(point, center) + 0.25 * next_steps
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


def try_dash_attack(
    mouse: dict,
    enemies: list[dict],
    memory: WorldMemory,
    danger_cells: set[Point],
    turn_no: int,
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

        max_range = config.DASH_BOOST_RANGE if cheese_count > 0 else config.DASH_RANGE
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
        )
        if path is None or len(path) > max_range:
            continue

        need_boost = len(path) > config.DASH_RANGE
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


class BotStrategy:
    """Основная стратегия отряда: разведка, сбор монет/экипировки, эвакуация и бой."""

    def __init__(self, memory: WorldMemory) -> None:
        self.memory = memory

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
                -dist(mouse["position"], center), mouse["id"],
            ),
            reverse=True,
        )
        self.memory.scout_ids = tuple((retained + [mouse["id"] for mouse in candidates])[:scout_count])

        # Носильщик остаётся постоянным, пока жив. При замене приоритет у мыши с монетами.
        if self.memory.carrier_id not in by_id:
            eligible = [mouse for mouse in mice if mouse["id"] not in self.memory.scout_ids]
            carrier = max(
                eligible,
                key=lambda mouse: (
                    mouse.get("pocket", {}).get("coins", 0),
                    mouse.get("hp", 100),
                    -dist(mouse["position"], center),
                    mouse["id"],
                ),
                default=None,
            )
            self.memory.carrier_id = carrier["id"] if carrier else None

    def decide_turn(self, arena: dict) -> dict:
        self.memory.update(arena)

        round_id = arena["roundId"]
        turn_no = arena["turnNo"]
        mice = arena.get("mice", [])
        enemies = arena.get("enemy", [])
        traps = arena.get("traps", [])

        danger_cells = predict_ball_danger_cells(traps, self.memory.y_up_sign, self.memory.walls)
        danger_cells.update(hidden_ball_danger_cells(traps, self.memory, turn_no))
        center = self.memory.get_estimated_center()
        exact_exit = config.EXIT_OVERRIDE or self.memory.confirmed_exit
        has_center_hint = exact_exit is not None or self.memory.spawn_based_center is not None or config.CENTER_HINT is not None
        self.assign_roles(mice, center)
        turns_left = max(1, config.TOTAL_TURNS - turn_no)

        commands: list[dict] = []
        claimed_targets: set[Point] = set()
        reserved_end_cells: set[Point] = set()
        scout_targets: set[Point] = set()

        ordered_mice = sorted(
            mice,
            key=lambda mouse: (
                mouse["id"] == self.memory.carrier_id and bool(mouse.get("pocket", {}).get("coins")),
                mouse["id"] in self.memory.scout_ids,
            ),
            reverse=True,
        )
        for mouse in ordered_mice:
            mid = mouse["id"]
            scout = mid in self.memory.scout_ids
            carrier = mid == self.memory.carrier_id
            pos = tuple(mouse["position"])
            speed = mouse.get("speed", 5)
            avoid_stop = self.memory.last_collision_destinations.get(mid)
            hp = mouse.get("hp", 100)
            pocket = mouse.get("pocket", {})
            coins = pocket.get("coins", 0)
            cheese = pocket.get("cheese", 0)
            equip = mouse.get("equipment", {})

            coins_cap = config.BASE_COINS_CAP + (config.BELT_BONUS if equip.get("belt", 0) else 0)
            cheese_cap = config.BASE_CHEESE_CAP + (config.BELT_BONUS if equip.get("belt", 0) else 0)

            # 1. Экстренное лечение, если HP <= 50 и есть сыр
            if hp <= 50 and cheese > 0:
                commands.append({"id": mid, "heal": 1})
                reserved_end_cells.add(pos)
                continue

            # 2. Атакующий рывок по выгодному врагу
            if not scout and not (carrier and coins):
                dash_cmd = try_dash_attack(mouse, enemies, self.memory, danger_cells, turn_no)
                if dash_cmd is not None:
                    commands.append(dash_cmd)
                    continue

            # 3. Если рядом опасный враг с готовым рывком — повернуться к нему лицом (защита от 50 HP в спину)
            if coins >= 3 and not carrier and not scout:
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
            if must_evacuate and exact_exit is not None and 0 < dist_to_center <= 150:
                path = bfs_path(
                    pos, {center}, self.memory, danger_cells, turn_no,
                    max_dist=150, danger_steps=speed, avoid_stop=avoid_stop,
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
                    path = bfs_path(pos, available_targets, self.memory, danger_cells, turn_no, max_dist=50, danger_steps=speed, avoid_stop=avoid_stop)
                    if path:
                        claimed_targets.add(path[-1])

            # 5. Если видимых целей нет — идём к границе тумана войны (или к центру)
            if path is None:
                frontier: set[Point] = set()
                for wx, wy in self.memory.walkable:
                    for nx, ny in ((wx + 1, wy), (wx - 1, wy), (wx, wy + 1), (wx, wy - 1)):
                        nxt = (nx, ny)
                        if nxt not in self.memory.walkable and nxt not in self.memory.walls:
                            frontier.add(nxt)
                frontier -= claimed_targets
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
                    path = scout_route(pos, probes, center, self.memory, danger_cells, turn_no, speed, avoid_stop)

                if path is None and scout:
                    separated = {
                        cell for cell in frontier if all(manhattan(cell, target) >= 8 for target in scout_targets)
                    }
                    scout_center = center if has_center_hint else pos
                    if scout_targets and separated:
                        path = scout_route(
                            pos, separated, scout_center, self.memory, danger_cells, turn_no, speed, avoid_stop,
                        )
                    if path is None and frontier:
                        path = scout_route(
                            pos, frontier, scout_center, self.memory, danger_cells, turn_no, speed, avoid_stop,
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
                            )
                    if path is None:
                        path = bfs_path(
                            pos, frontier, self.memory, danger_cells, turn_no,
                            max_dist=40, danger_steps=speed, avoid_stop=avoid_stop,
                        )
                if path:
                    claimed_targets.add(path[-1])
                    if scout:
                        scout_targets.add(path[-1])
                        self.memory.scout_targets[mid] = path[-1]

            if path:
                step_path = path[:speed]
                # Избегаем коллизий конечных клеток между своими мышами
                while step_path and (step_path[-1] in reserved_end_cells or step_path[-1] == avoid_stop):
                    step_path.pop()
                if step_path:
                    reserved_end_cells.add(step_path[-1])
                    commands.append({"id": mid, "path": [list(p) for p in step_path]})
                    continue

            reserved_end_cells.add(pos)

        self.memory.remember_paths(turn_no, commands)
        return {
            "roundId": round_id,
            "turnNo": turn_no,
            "mice": commands,
        }

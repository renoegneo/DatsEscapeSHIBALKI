from itertools import combinations
from math import hypot
from typing import Iterable
if __package__:
    from .config import CENTER_HINT, EXIT_OVERRIDE
else:
    from config import CENTER_HINT, EXIT_OVERRIDE

Point = tuple[int, int]


class WorldMemory:
    """Глобальная память карты и объектов в рамках одного раунда."""

    def __init__(self) -> None:
        self.round_id: str | None = None
        self.walkable: set[Point] = set()
        self.walls: set[Point] = set()
        self.blocked_spawn_entries: set[tuple[Point, Point]] = set()
        self._last_turn: int | None = None
        self._last_paths: dict[str, list[Point]] = {}
        self.last_collision_destinations: dict[str, Point] = {}
        # Ловушки: клетка -> ход, на котором она снова станет активной (turnNo + 6)
        self.traps_reactivate_at: dict[Point, int] = {}

        self.known_coins: dict[Point, int] = {}
        self.known_cheese: dict[Point, int] = {}
        self.known_bags: dict[Point, dict] = {}
        self.known_equip: dict[str, set[Point]] = {
            "boots": set(),
            "armor": set(),
            "belt": set(),
            "cap": set(),
        }

        self.min_x = 10**9
        self.max_x = -(10**9)
        self.min_y = 10**9
        self.max_y = -(10**9)
        self.spawn_centers: list[tuple[float, float]] = []
        self.spawn_based_center: Point | None = None

        # Авто-определение оси Y по факту первого движения (up = +Y или -Y)
        self.y_up_sign = -1
        self._y_up_confirmed = False
        self._last_positions: dict[str, Point] = {}

    def reset(self, round_id: str) -> None:
        self.__init__()
        self.round_id = round_id

    def _update_bounds(self, pts: Iterable[Point]) -> None:
        for x, y in pts:
            if x < self.min_x:
                self.min_x = x
            if x > self.max_x:
                self.max_x = x
            if y < self.min_y:
                self.min_y = y
            if y > self.max_y:
                self.max_y = y

    def _observe_spawn(self, mice: list[dict]) -> None:
        if len(mice) != 5 or any(m["id"] in self._last_positions for m in mice):
            return
        positions = [m["position"] for m in mice]
        sx = sum(x for x, _ in positions) / len(positions)
        sy = sum(y for _, y in positions) / len(positions)
        if any(hypot(x - sx, y - sy) > 4 for x, y in positions):
            return
        if any(hypot(x - sx, y - sy) < 20 for x, y in self.spawn_centers):
            return
        self.spawn_centers.append((sx, sy))
        if len(self.spawn_centers) < 3:
            return

        # Выбираем самую длинную хорду и далёкую от неё точку.
        (ax, ay), (bx, by) = max(
            combinations(self.spawn_centers, 2),
            key=lambda pair: hypot(pair[1][0] - pair[0][0], pair[1][1] - pair[0][1]),
        )
        ux, uy = bx - ax, by - ay
        cx, cy = max(self.spawn_centers, key=lambda p: abs(ux * (p[1] - ay) - uy * (p[0] - ax)))
        vx, vy = cx - ax, cy - ay
        cross = ux * vy - uy * vx
        chord = hypot(ux, uy)
        if chord < 60 or abs(cross) < chord * 30:
            return
        u2, v2 = ux * ux + uy * uy, vx * vx + vy * vy
        x = ax + (u2 * vy - v2 * uy) / (2 * cross)
        y = ay + (ux * v2 - vx * u2) / (2 * cross)
        radius = hypot(x - ax, y - ay)
        if all(abs(hypot(px - x, py - y) - radius) <= 6 for px, py in self.spawn_centers):
            self.spawn_based_center = (round(x), round(y))

    def update(self, arena: dict) -> None:
        round_id = arena.get("roundId")
        if round_id != self.round_id:
            self.reset(round_id)

        turn_no = arena.get("turnNo", 0)

        # 1. Обновляем проходимые клетки и стены
        vis_cells = {tuple(c) for c in arena.get("cells", [])}
        vis_walls = {tuple(w) for w in arena.get("walls", [])}
        self.walkable.update(vis_cells)
        self.walls.update(vis_walls)
        self._update_bounds(vis_cells)
        self._update_bounds(vis_walls)

        self.last_collision_destinations.clear()

        # Сохраняем только подтверждённые препятствия с предыдущего хода.
        if self._last_turn is not None and turn_no == self._last_turn + 1:
            for move in arena.get("moves", []):
                mouse_id = move.get("mouseId")
                path = self._last_paths.get(mouse_id, [])
                steps = move.get("steps")
                if not isinstance(steps, int) or not 0 <= steps <= len(path):
                    continue
                if move.get("requested") != len(path):
                    continue
                previous = path[steps - 1] if steps else self._last_positions.get(mouse_id)
                if previous is None or tuple(move.get("position") or ()) != previous:
                    continue
                facing = move.get("facing")
                if steps and not self._y_up_confirmed and facing in ("up", "down"):
                    before = path[steps - 2] if steps > 1 else self._last_positions.get(mouse_id)
                    if before is not None and before[0] == previous[0]:
                        dy = previous[1] - before[1]
                        if abs(dy) == 1:
                            self.y_up_sign = dy if facing == "up" else -dy
                            self._y_up_confirmed = True

                if steps == len(path):
                    continue
                reason = move.get("reason")
                if reason == "collision" and steps == 0:
                    self.last_collision_destinations[mouse_id] = path[-1]
                blocked = path[steps]
                if reason == "wall":
                    self.walls.add(blocked)
                elif reason == "spawn":
                    self.blocked_spawn_entries.add((previous, blocked))

        mice = arena.get("mice", [])
        self._observe_spawn(mice)
        self._last_positions = {m["id"]: tuple(m["position"]) for m in mice}

        # Ловушки остаются в памяти и после повторного включения.
        for event in arena.get("trapEvents", []):
            if event.get("type") in ("hatch", "teleport"):
                self.traps_reactivate_at[tuple(event["position"])] = turn_no + 6

        # 4. Обновляем лут: удаляем то, что пропало из текущего обзора
        for p in list(self.known_coins.keys()):
            if p in vis_cells:
                del self.known_coins[p]
        for c in arena.get("coins", []):
            self.known_coins[(c[0], c[1])] = c[2] if len(c) > 2 else 1

        for p in list(self.known_cheese.keys()):
            if p in vis_cells:
                del self.known_cheese[p]
        for ch in arena.get("cheese", []):
            self.known_cheese[(ch[0], ch[1])] = ch[2] if len(ch) > 2 else 1

        for p in list(self.known_bags.keys()):
            if p in vis_cells:
                del self.known_bags[p]
        for b in arena.get("bags", []):
            self.known_bags[tuple(b["position"])] = b

        equip_map = {
            "boots": "boots",
            "armor": "armors",
            "belt": "belts",
            "cap": "caps",
        }
        for kind, api_key in equip_map.items():
            for p in list(self.known_equip[kind]):
                if p in vis_cells:
                    self.known_equip[kind].remove(p)
            for pos in arena.get(api_key, []):
                self.known_equip[kind].add(tuple(pos))

    def remember_paths(self, turn_no: int, commands: list[dict]) -> None:
        self._last_turn = turn_no
        self._last_paths = {
            command["id"]: [tuple(point) for point in command["path"]]
            for command in commands
            if command.get("path") and "target" not in command
        }

    def is_trap_dangerous(self, pos: Point, turn_no: int) -> bool:
        reactivate = self.traps_reactivate_at.get(pos)
        if reactivate is None:
            return False
        # Если ловушка отключена до turn_no + 6, то на ходах < reactivate она безопасна
        return turn_no >= reactivate

    def get_estimated_center(self) -> Point:
        if EXIT_OVERRIDE is not None:
            return EXIT_OVERRIDE
        if self.spawn_based_center is not None:
            return self.spawn_based_center
        if CENTER_HINT is not None:
            return CENTER_HINT
        if self.min_x > self.max_x:
            return (0, 0)
        return ((self.min_x + self.max_x) // 2, (self.min_y + self.max_y) // 2)

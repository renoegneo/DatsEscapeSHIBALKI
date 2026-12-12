from collections import deque
from itertools import combinations
from math import hypot
import re
from typing import Iterable
if __package__:
    from .config import CENTER_HINT, EXIT_OVERRIDE
else:
    from config import CENTER_HINT, EXIT_OVERRIDE

Point = tuple[int, int]


EVACUATION = re.compile(
    r"\bmouse (?P<id>[\w-]+) (?:at \[(?P<x>-?\d+)[ ,]+(?P<y>-?\d+)\] )?"
    r"(?:successfully )?(?:evacuated|escaped)\b",
    re.IGNORECASE,
)
LOG_POSITION = re.compile(r"\bat \[(-?\d+)[ ,]+(-?\d+)\]")


class WorldMemory:
    """Глобальная память карты и объектов в рамках одного раунда."""

    def __init__(self) -> None:
        self.round_id: str | None = None
        self.arena_center: Point | None = None
        self.stalled_since: int | None = None
        self.stalled_roster: frozenset[str] = frozenset()
        self.stalled_area = 0
        self.best_radius = float("inf")
        self.walkable: set[Point] = set()
        self.walls: set[Point] = set()
        self.blocked_spawn_entries: set[tuple[Point, Point]] = set()
        self._last_turn: int | None = None
        self._last_paths: dict[str, list[Point]] = {}
        self._last_dashes: set[str] = set()
        self.enemy_positions: dict[str, Point] = {}
        self.previous_enemy_positions: dict[str, Point] = {}
        self.last_collision_destinations: dict[str, Point] = {}
        # Ловушки: клетка -> ход повторного включения
        self.traps_reactivate_at: dict[Point, int] = {}
        self.ball_sightings: dict[tuple[Point, str], int] = {}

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
        self.spawn_origin: Point | None = None
        self.depart_until = 0
        self.spawn_centers: list[tuple[float, float]] = []
        self.spawn_based_center: Point | None = None
        # Состав команды берём из первого ответа арены, чтобы смена размера отряда
        # не требовала зашитого числа в алгоритме распознавания спавна.
        self.roster_size: int | None = None
        self.confirmed_exit: Point | None = None
        self.pending_exit_positions: dict[str, Point] = {}
        self.round_mouse_ids: set[str] = set()
        self.visited_positions: set[Point] = set()
        self.scout_passages: set[Point] = set()
        self.staging_targets: dict[str, Point] = {}
        self.tried_staging: dict[str, set[Point]] = {}
        self.scout_ids: tuple[str, ...] = ()
        self.squad_leaders: dict[str, str] = {}
        self.recent_positions: dict[str, deque[Point]] = {}
        self.scout_targets: dict[str, Point] = {}
        self.carrier_goal: Point | None = None
        self.scout_trails: dict[str, deque[Point]] = {}
        self.scout_detours: dict[str, tuple[Point, int]] = {}
        self.carrier_loop_stops: dict[str, tuple[set[Point], int]] = {}
        self.inspected_facings: dict[str, tuple[Point, set[str]]] = {}
        self.carrier_id: str | None = None

        # Авто-определение оси Y по факту первого движения (up = +Y или -Y)
        self.y_up_sign = -1
        self._y_up_confirmed = False
        self._last_positions: dict[str, Point] = {}

    @property
    def scout_id(self) -> str | None:
        return self.scout_ids[0] if self.scout_ids else None

    def is_looping(self, mouse_id: str) -> bool:
        history = tuple(self.recent_positions.get(mouse_id, ()))
        if len(history) < 6:
            return False
        if len(set(history[-6:])) <= 3:
            return True
        return any(
            len(history) >= 2 * period and history[-2 * period:-period] == history[-period:]
            for period in (3, 4, 5)
        )

    def repeated_stops(self, mouse_id: str, turn_no: int) -> set[Point]:
        history = tuple(self.recent_positions.get(mouse_id, ()))
        blocked, until = self.carrier_loop_stops.get(mouse_id, (set(), -1))
        if turn_no > until:
            blocked = set()
        for period in range(2, len(history) // 2 + 1):
            cycle = history[-period:]
            if len(set(cycle)) > 1 and history[-2 * period:-period] == cycle:
                blocked = blocked | set(cycle)
                self.carrier_loop_stops[mouse_id] = (blocked, turn_no + 8)
                break
        return blocked

    def inspect_new_direction(self, mouse_id: str, position: Point, facing: str) -> str | None:
        old_position, inspected = self.inspected_facings.get(mouse_id, (position, set()))
        if old_position != position:
            inspected = set()
        inspected.add(facing)
        self.inspected_facings[mouse_id] = (position, inspected)
        for direction in ("up", "right", "down", "left"):
            if direction not in inspected:
                inspected.add(direction)
                return direction
        return None

    def avoid_scout_area(self, mouse_id: str, turn_no: int) -> Point | None:
        detour = self.scout_detours.get(mouse_id)
        if detour and turn_no <= detour[1]:
            return detour[0]
        history = self.recent_positions[mouse_id]
        if self.is_looping(mouse_id):
            target = self.scout_targets.get(mouse_id, history[-1])
            self.scout_detours[mouse_id] = (target, turn_no + 7)
            history.clear()
            return target
        self.scout_detours.pop(mouse_id, None)
        return None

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
        if not mice:
            return
        # Ручка настройки: размер отряда берём как максимум из виденного,
        # чтобы перезапуск бота посреди раунда не занизил число
        self.roster_size = max(self.roster_size or 0, len(mice))
        if len(mice) != self.roster_size or any(m["id"] in self._last_positions for m in mice):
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

    def update(self, arena: dict, *, track_traps: bool = False, track_progress: bool = False, together: bool = False) -> None:
        round_id = arena.get("roundId")
        if round_id != self.round_id:
            self.reset(round_id)

        size = arena.get("size")
        if (isinstance(size, (list, tuple)) and len(size) == 2
                and all(type(n) is int and n >= 5 for n in size)):
            self.arena_center = (size[0] // 2, size[1] // 2)

        turn_no = arena.get("turnNo", 0)
        self.previous_enemy_positions = self.enemy_positions if self._last_turn == turn_no - 1 else {}
        self.enemy_positions = {enemy["id"]: tuple(enemy["position"]) for enemy in arena.get("enemy", [])}

        # 1. Обновляем проходимые клетки и стены
        vis_cells = {tuple(c) for c in arena.get("cells", [])}
        vis_walls = {tuple(w) for w in arena.get("walls", [])}
        self.walkable.update(vis_cells)
        self.walls.update(vis_walls)
        self._update_bounds(vis_cells)
        self._update_bounds(vis_walls)

        self.last_collision_destinations.clear()
        if track_progress and self._last_turn != turn_no - 1:
            self.scout_trails.clear()
            self.scout_targets.clear()

        if track_traps:
            for move in arena.get("moves", []):
                if move.get("reason") == "trap" and len(move.get("position") or ()) == 2:
                    # moves describes turn N-1. The hatch reopens at N+5.
                    self.traps_reactivate_at[tuple(move["position"])] = turn_no + 5

        # Сохраняем только подтверждённые препятствия с предыдущего хода.
        if self._last_turn is not None and turn_no == self._last_turn + 1:
            alive_ids = {mouse["id"] for mouse in arena.get("mice", [])}
            for move in arena.get("moves", []):
                if move.get("reason") in ("evacuated", "evacuation"):
                    position = move.get("position")
                    if isinstance(position, (list, tuple)) and len(position) == 2:
                        self.confirmed_exit = tuple(position)
                        self.visited_positions.add(self.confirmed_exit)
                mouse_id = move.get("mouseId")
                path = self._last_paths.get(mouse_id, [])
                steps = move.get("steps")
                if not isinstance(steps, int) or not 0 <= steps <= len(path):
                    continue
                if move.get("requested") != len(path):
                    continue
                expected_action = "dash" if mouse_id in self._last_dashes else "move"
                if move.get("action") not in (None, expected_action):
                    continue
                previous = path[steps - 1] if steps else self._last_positions.get(mouse_id)
                reported_position = tuple(move.get("position") or ())
                if move.get("reason") == "teleport" and mouse_id in self._last_paths:
                    if track_progress:
                        self.scout_trails.pop(mouse_id, None)
                        self.scout_targets.pop(mouse_id, None)
                    # Сервер сообщает пройденный префикс и отдельную точку приземления.
                    if track_traps and previous is not None:
                        self.traps_reactivate_at[previous] = turn_no + 5
                    traversed = set(path[:steps])
                    if len(reported_position) == 2:
                        traversed.add(reported_position)
                    self.visited_positions.update(traversed)
                    if mouse_id in self.scout_ids:
                        self.scout_passages.update(traversed)
                    continue
                if previous is None or reported_position != previous:
                    continue

                self.visited_positions.update(path[:steps])
                if mouse_id in self.scout_ids:
                    self.scout_passages.update(path[:steps])
                    start = self._last_positions.get(mouse_id)
                    if track_progress and start is not None and steps:
                        trail = self.scout_trails.setdefault(mouse_id, deque(maxlen=24))
                        trail.append(start)
                        trail.extend(path[:steps - 1])
                if mouse_id not in alive_ids and move.get("completed") and steps == len(path):
                    self.pending_exit_positions[mouse_id] = previous

                facing = move.get("facing")
                if steps and mouse_id not in self._last_dashes and not self._y_up_confirmed and facing in ("up", "down"):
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
        if not mice:
            self.spawn_origin = None
        if len(mice) == 7 and not self._last_positions and self.arena_center:
            origin = tuple(round(sum(m["position"][i] for m in mice) / 7) for i in range(2))
            cx, cy = self.arena_center
            if (hypot(origin[0]-cx, origin[1]-cy) >= 0.88 * min(cx, cy)
                    and all(hypot(m["position"][0]-origin[0], m["position"][1]-origin[1]) <= 5
                            for m in mice)):
                self.spawn_origin = origin
                self.depart_until = turn_no + (32 if together else 18)
        self._observe_spawn(mice)
        self._last_positions = {m["id"]: tuple(m["position"]) for m in mice}
        if self._last_turn is not None and turn_no != self._last_turn + 1:
            self.recent_positions.clear()
        self.recent_positions = {
            mouse_id: self.recent_positions.get(mouse_id, deque(maxlen=10))
            for mouse_id in self._last_positions
        }
        for mouse_id, position in self._last_positions.items():
            self.recent_positions[mouse_id].append(position)
        self.staging_targets = {
            mid: target for mid, target in self.staging_targets.items() if mid in self._last_positions
        }
        self.tried_staging = {
            mid: targets for mid, targets in self.tried_staging.items() if mid in self._last_positions
        }
        if track_progress:
            self.scout_trails = {
                mid: trail for mid, trail in self.scout_trails.items()
                if mid in self._last_positions and mid in self.scout_ids
            }
        self.scout_targets = {mid: target for mid, target in self.scout_targets.items() if mid in self._last_positions}
        self.scout_detours = {mid: detour for mid, detour in self.scout_detours.items() if mid in self._last_positions}
        self.visited_positions.update(self._last_positions.values())
        self.round_mouse_ids.update(self._last_positions)

        self.ball_sightings = {
            key: seen_at for key, seen_at in self.ball_sightings.items()
            if turn_no - seen_at <= 3
        }
        for trap in arena.get("traps", []):
            if trap.get("type") == "ball" and trap.get("active", True):
                self.ball_sightings[(tuple(trap["position"]), trap["facing"])] = turn_no

        # trapEvents описывает предыдущий ход. Ловушка включается через шесть ходов после него.
        for event in arena.get("trapEvents", []):
            if event.get("type") in ("hatch", "teleport"):
                self.traps_reactivate_at[tuple(event["position"])] = turn_no + 5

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

    def observe_server_logs(self, records: list[dict] | dict) -> None:
        events = records if isinstance(records, list) else records.get("logs", [])
        for event in events:
            message = event.get("message", "")
            match = EVACUATION.search(message)
            if match is None or match.group("id") not in self.round_mouse_ids:
                continue
            x, y = match.group("x", "y")
            if x is not None and y is not None:
                self.confirmed_exit = (int(x), int(y))
                self.visited_positions.add(self.confirmed_exit)
                continue
            location = LOG_POSITION.search(message, match.end())
            if location:
                self.confirmed_exit = tuple(map(int, location.groups()))
            elif match.group("id") in self.pending_exit_positions:
                self.confirmed_exit = self.pending_exit_positions[match.group("id")]
            if self.confirmed_exit is not None:
                self.visited_positions.add(self.confirmed_exit)

    def should_recall(self, arena, turns_left, exact_exit):
        """Only recall a stalled, empty remnant with time to start a new run."""
        mice = arena.get("mice", [])
        turn = arena["turnNo"]
        if (not 1 <= len(mice) <= 2 or turns_left <= 60 or not self.arena_center
                or exact_exit or self.confirmed_exit or arena.get("enemy") or arena.get("coins")
                or any(m.get("pocket", {}).get("coins") != 0 for m in mice)):
            self.stalled_since = None
            return False
        radius = min(hypot(m["position"][0] - self.arena_center[0],
                           m["position"][1] - self.arena_center[1]) for m in mice)
        if radius <= 60:
            self.stalled_since = None
            return False
        roster = frozenset(m["id"] for m in mice)
        if (self.stalled_since is None or self._last_turn != turn - 1
                or roster != self.stalled_roster or radius < self.best_radius
                or len(self.walkable) > self.stalled_area):
            self.stalled_since = turn
            self.stalled_roster = roster
            self.best_radius = radius
            self.stalled_area = len(self.walkable)
            return False
        if turn - self.stalled_since < 25:
            return False
        # Never resend every turn if the server declines the command.
        self.stalled_since = None
        return True

    def remember_paths(self, turn_no: int, commands: list[dict]) -> None:
        self._last_turn = turn_no
        self._last_dashes = {command["id"] for command in commands if "target" in command}
        self._last_paths = {
            command["id"]: [
                tuple(point) for point in (
                    command["path"][:-1] if command["id"] in self._last_dashes else command["path"]
                )
            ]
            for command in commands
            if command.get("path")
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
        if self.confirmed_exit is not None:
            return self.confirmed_exit
        if self.spawn_based_center is not None:
            return self.spawn_based_center
        if CENTER_HINT is not None:
            return CENTER_HINT
        if self.min_x > self.max_x:
            return (0, 0)
        return ((self.min_x + self.max_x) // 2, (self.min_y + self.max_y) // 2)

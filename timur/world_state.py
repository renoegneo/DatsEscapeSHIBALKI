from typing import Iterable
if __package__:
    from .config import EXIT_OVERRIDE
else:
    from config import EXIT_OVERRIDE

Point = tuple[int, int]


class WorldMemory:
    """Глобальная память карты и объектов в рамках одного раунда."""

    def __init__(self) -> None:
        self.round_id: str | None = None
        self.walkable: set[Point] = set()
        self.walls: set[Point] = set()
        self.spawn_blocked: set[Point] = set()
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

        # Авто-определение оси Y по факту первого движения (up = +Y или -Y)
        self.y_up_sign: int | None = None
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

        # 2. Авто-калибровка оси Y (up: +1 или -1) по реальным результатам хода
        if self.y_up_sign is None:
            for mr in arena.get("moves", []):
                mid = mr.get("mouseId")
                pos = tuple(mr.get("position", []))
                facing = mr.get("facing")
                prev = self._last_positions.get(mid)
                if prev and len(pos) == 2 and facing in ("up", "down"):
                    dy = pos[1] - prev[1]
                    if dy != 0:
                        if facing == "up":
                            self.y_up_sign = 1 if dy > 0 else -1
                        else:
                            self.y_up_sign = -1 if dy > 0 else 1
                        break

        for m in arena.get("mice", []):
            self._last_positions[m["id"]] = tuple(m["position"])

        # 3. Фиксируем сработавшие ловушки и запрещённые входы в спавн
        for te in arena.get("trapEvents", []):
            pos = tuple(te["position"])
            if te.get("type") in ("hatch", "teleport"):
                self.traps_reactivate_at[pos] = turn_no + 6

        for mr in arena.get("moves", []):
            if mr.get("reason") == "spawn":
                # Не знаем точную следующую клетку, если путь длинный, но учтём в будущем
                pass

        # Очищаем устаревшие неактивные ловушки (если уже активировались — всё равно избегаем)
        # Оставляем их в памяти, но считаем опасными, когда turn_no >= reactivate_at - 1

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

    def is_trap_dangerous(self, pos: Point, turn_no: int) -> bool:
        reactivate = self.traps_reactivate_at.get(pos)
        if reactivate is None:
            return False
        # Если ловушка отключена до turn_no + 6, то на ходах < reactivate она безопасна
        return turn_no >= reactivate

    def get_estimated_center(self) -> Point:
        if EXIT_OVERRIDE is not None:
            return EXIT_OVERRIDE
        if self.min_x > self.max_x:
            return (0, 0)
        return ((self.min_x + self.max_x) // 2, (self.min_y + self.max_y) // 2)

"""Выбор рывков, защиты и лечения."""
from typing import NamedTuple

if __package__:
    from . import config
    from .navigation import bfs_path, get_dir_vectors, manhattan
    from .world_state import Point, WorldMemory
else:
    import config
    from navigation import bfs_path, get_dir_vectors, manhattan
    from world_state import Point, WorldMemory


def try_dash_attack(
    mouse: dict,
    enemies: list[dict],
    memory: WorldMemory,
    danger_cells: set[Point],
    turn_no: int,
    *, reserved_stops: set[Point] | None = None, tactical: bool = False, balanced: bool = False,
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

        if balanced:
            normal_range = config.dash_limit(mouse)
            max_range = config.dash_limit(mouse, cheese_count > 0)
        else:
            boots = 2 if tactical and mouse.get("equipment", {}).get("boots") else 0
            normal_range = config.DASH_RANGE + boots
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
        need_boost = len(path) > normal_range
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


def approaching_threat(mouse: dict, enemies: list[dict], memory: WorldMemory, *, balanced=False) -> Point | None:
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
        cheese = bool(enemy.get("pocket", {}).get("cheese"))
        if balanced:
            limit = config.dash_limit(enemy, cheese)
        else:
            limit = config.DASH_BOOST_RANGE if cheese else config.DASH_RANGE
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


def threatens_group(enemy, allies, memory):
    """Measure enemy movement against fixed ally positions, not our own approach."""
    current = tuple(enemy["position"])
    old = memory.previous_enemy_positions.get(enemy["id"])
    for ally in allies:
        pos = tuple(ally["position"])
        gap = manhattan(pos, current)
        if gap <= 2:
            return True
        if old is not None and manhattan(pos, old) < gap:
            continue
        if gap <= 4 or (gap <= 6 and enemy.get("dashCooldown", 0) <= 1
                        and old is not None and manhattan(pos, old) > gap):
            return True
    return False


def squad_attacks(mice, enemies, memory, danger, next_ball, turn_no, zone, guarded,
                  *, reserved=(), defend_allies=None, departing=(), balanced=False):
    """Plan simultaneous hits, sharing a target only from distinct landing cells."""
    if not enemies:
        return {}
    occupied = {tuple(m["position"]) for m in mice + enemies}
    occupied.update(reserved)
    directions = get_dir_vectors(memory.y_up_sign)
    options = {}
    for enemy in enemies:
        if enemy.get("immunityTurns", 0) > 0:
            continue
        if defend_allies is not None and not threatens_group(enemy, defend_allies, memory):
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
            if defend_allies is not None and manhattan(pos, stop) > 2:
                if not any(a["id"] != mid and manhattan(a["position"], stop) <= 6 for a in defend_allies):
                    continue
            order = try_dash_attack(
                mouse, [enemy], memory, danger, turn_no,
                reserved_stops=occupied - {pos} if guarded else None, tactical=True, balanced=balanced,
            )
            if not order:
                continue
            steps = len(order["path"]) - 1
            if defend_allies is not None and steps > (2 if mid in departing else 5):
                # Long moves are for rescuing an ally, never for chasing a distant target.
                if (not balanced or mid in departing or cargo or not enemy.get("dashCooldown")
                        or not any(a["id"] != mid and manhattan(a["position"], target) <= 2
                                   for a in defend_allies)
                        or any(tuple(p) not in memory.visited_positions or tuple(p) in occupied
                               for p in order["path"][:-1])):
                    continue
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

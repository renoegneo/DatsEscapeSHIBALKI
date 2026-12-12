"""Порядок принятия решений и резервирование клеток на ход."""
from math import dist

if __package__:
    from . import config
    from .world_state import Point, WorldMemory
    from .navigation import (
        BALL_STEPS_PER_TURN, manhattan, get_dir_vectors, direction_between, ball_trajectory,
        predict_ball_danger_cells, hidden_ball_danger_cells, bfs_path, scout_route,
        spawn_routes, frontier_route, verified_carrier_route, staging_route, visible_inward_route, safe_move_prefix, scout_move_prefix,
    )
    from .combat import try_dash_attack, approaching_threat, needs_heal, squad_attacks
    from .squad import (
        convoy_route, alternate_step, group_leaders, support_route, supply_routes, reconnect_carrier, intercept_route,
    )
else:
    import config
    from world_state import Point, WorldMemory
    from navigation import (
        BALL_STEPS_PER_TURN, manhattan, get_dir_vectors, direction_between, ball_trajectory,
        predict_ball_danger_cells, hidden_ball_danger_cells, bfs_path, scout_route,
        spawn_routes, frontier_route, verified_carrier_route, staging_route, visible_inward_route, safe_move_prefix, scout_move_prefix,
    )
    from combat import try_dash_attack, approaching_threat, needs_heal, squad_attacks
    from squad import (
        convoy_route, alternate_step, group_leaders, support_route, supply_routes, reconnect_carrier, intercept_route,
    )


class BotStrategy:
    """Основная стратегия отряда: разведка, сбор монет/экипировки, эвакуация и бой."""

    def __init__(self, memory: WorldMemory, *, flags=()) -> None:
        self.memory = memory
        self.flags = frozenset(flags)

    def assign_roles(self, mice: list[dict], center: Point) -> None:
        if "DATS_CONVOY_ENTRY" in self.flags:
            healthy = [m for m in mice if m.get("hp", 100) * 2 > (m.get("maxHp") or 100)
                       and not m.get("pocket", {}).get("coins")]
            old = self.memory.scout_id
            healthy.sort(key=lambda m: (
                bool(m.get("equipment", {}).get("cap")),
                m["id"] == old, m.get("hp", 100),
                -dist(m["position"], center)), reverse=True)
            self.memory.scout_ids = tuple(m["id"] for m in healthy[:1])
            carriers = [m for m in mice if m["id"] not in self.memory.scout_ids]
            self.memory.carrier_id = max(
                carriers, key=lambda m: (m.get("pocket", {}).get("coins", 0),
                                         m["id"] == self.memory.carrier_id),
                default={"id": None})["id"]
            return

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
        balanced = "DATS_BALANCE_8_11" in self.flags
        if balanced:
            # Normalise incomplete recordings without mutating raw arena frames.
            arena = {**arena, "mice": [
                m if "speed" in m else dict(m, speed=config.arena_speed(m))
                for m in arena.get("mice", [])
            ]}
        convoy = "DATS_CONVOY_ENTRY" in self.flags
        fast_scout = "DATS_FAST_SCOUT" in self.flags
        together = "DATS_STAY_INWARD" in self.flags
        self.memory.update(
            arena, track_traps="DATS_TRAP_MEMORY" in self.flags,
            track_progress=convoy or "DATS_SCOUT_PROGRESS" in self.flags, together=together,
        )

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
        old_carrier = self.memory.carrier_id
        self.assign_roles(mice, center)
        if len(mice) != 1 or old_carrier != self.memory.carrier_id:
            self.memory.carrier_goal = None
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

        if ("DATS_STALLED_RECALL" in self.flags
                and self.memory.should_recall(arena, turns_left, exact_exit)):
            for m in mice:
                mid = m["id"]
                role = "scout" if mid in self.memory.scout_ids else (
                    "carrier" if mid == self.memory.carrier_id else "collector")
                commands.append({"id": mid, "recall": True})
                record(mid, role, "recall", reason="stalled_without_cargo")
            self.memory.remember_paths(turn_no, commands)
            return {"roundId": round_id, "turnNo": turn_no, "mice": commands}

        departure = {}
        if "DATS_SPAWN_EXIT" in self.flags and self.memory.arena_center:
            departure = spawn_routes(
                mice, enemies, self.memory.arena_center, self.memory, danger_cells, next_ball_cells,
                turn_no, {m["id"] for m in mice if needs_heal(m, next_ball_cells)},
                together=together, fast_scout=fast_scout,
            )
            reserved_end_cells.update(route[-1] for route in departure.values())
        defend = convoy or "DATS_DEFEND_ROUTE" in self.flags
        outside = set()
        if convoy:
            # A measured depth replaces the time-limited spawn phase for combat.
            if self.memory.arena_center:
                rim = min(self.memory.arena_center)
                outside = {m["id"] for m in mice
                           if dist(m["position"], self.memory.arena_center) > rim - 24}
            else:
                outside = {m["id"] for m in mice}
        recovering = {m["id"] for m in mice
                      if convoy and m.get("hp", 100)*2 <= (m.get("maxHp") or 100)}
        coordinated = defend or "DATS_SQUAD_COMBAT" in self.flags
        protected = {m["id"] for m in mice if (departure or defend) and m.get("immunityTurns", 0) > 0}
        fighters = [m for m in mice if (defend or m["id"] not in departure)
                    and m["id"] not in protected | outside | recovering]
        unavailable = reserved_end_cells | occupied_now if departure or defend else set()
        attacks = squad_attacks(
            fighters, enemies, self.memory,
            danger_cells, next_ball_cells, turn_no, zone,
            "DATS_GUARD_DASH" in self.flags, reserved=unavailable,
            defend_allies=mice if defend else None, departing=departure, balanced=balanced,
        ) if coordinated else {}
        if convoy and self.memory.arena_center:
            for mid, order in list(attacks.items()):
                member = next(m for m in mice if m["id"] == mid)
                stop = order["path"][-2] if len(order["path"]) > 1 else member["position"]
                if dist(stop, self.memory.arena_center) > min(self.memory.arena_center) - 24:
                    del attacks[mid]
        for m in mice:
            attack = attacks.get(m["id"])
            if attack:
                planned = departure.pop(m["id"], None)
                if planned:
                    reserved_end_cells.discard(planned[-1])
                end = attack["path"][-2] if len(attack["path"]) > 1 else m["position"]
                reserved_end_cells.add(tuple(end))

        formation = "DATS_FORMATION" in self.flags and len(mice) > 1
        leaders = group_leaders(mice, self.memory) if formation else {}
        if convoy and formation and self.memory.scout_id:
            leaders = {m["id"]: self.memory.scout_id for m in mice}
            self.memory.squad_leaders = leaders
        positions = {m["id"]: tuple(m["position"]) for m in mice}
        if formation:
            # Only group leaders open new exploration corridors at full speed.
            reserved_end_cells.update(positions.values())
        supplies = supply_routes(
            mice, arena, self.memory, danger_cells, next_ball_cells,
            reserved_end_cells | occupied_now, set(attacks) | set(departure), zone,
        ) if "DATS_SUPPLIES" in self.flags else {}
        for route in supplies.values():
            claimed_targets.add(route[-1])
            reserved_end_cells.add(route[-1])

        reconnect = reconnect_carrier(
            mice, cargo, self.memory, danger_cells, turn_no,
            set(attacks) | set(departure) | set(supplies) | {m["id"] for m in mice if needs_heal(m, next_ball_cells)},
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

            if convoy and mid in recovering and start_safe:
                own_supply = supplies.get(mid)
                if own_supply:
                    reserved_end_cells.discard(own_supply[-1])
                goals = set(self.memory.known_cheese) - reserved_end_cells - {pos}
                route = bfs_path(pos, goals, self.memory, danger_cells, turn_no,
                                 max_dist=80, danger_steps=speed,
                                 domain=self.memory.visited_positions) if goals else None
                steps = safe_move_prefix(route or [], speed, False, self.memory, danger_cells, turn_no)
                while steps and steps[-1] in reserved_end_cells:
                    steps.pop()
                recovery_goal = route[-1] if route else pos
                recovery_branch = "recover_cheese"
                if not steps and self.memory.scout_id and self.memory.scout_id != mid:
                    leader = self.memory.scout_id
                    anchor = next(tuple(m["position"]) for m in mice if m["id"] == leader)
                    steps = convoy_route(mouse, leader, anchor, self.memory, danger_cells,
                                         turn_no, reserved_end_cells | occupied_now | next_ball_cells)
                    recovery_goal, recovery_branch = anchor, "recover_follow"
                if steps:
                    commands.append({"id": mid, "path": [list(p) for p in steps]})
                    reserved_end_cells.add(steps[-1])
                    record(mid, role, recovery_branch, recovery_goal)
                else:
                    commands.append({"id": mid, "facing": mouse["facing"]})
                    reserved_end_cells.add(pos)
                    record(mid, role, "recover_wait", pos, "no_checked_cheese_route")
                continue

            if convoy and mid not in attacks and self.memory.scout_id and mid != self.memory.scout_id and start_safe:
                leader = self.memory.scout_id
                anchor = next(tuple(m["position"]) for m in mice if m["id"] == leader)
                blocked = reserved_end_cells | occupied_now | next_ball_cells | {avoid_stop}
                steps = convoy_route(mouse, leader, anchor, self.memory, danger_cells,
                                     turn_no, blocked)
                if steps:
                    commands.append({"id": mid, "path": [list(p) for p in steps]})
                    reserved_end_cells.add(steps[-1])
                    record(mid, role, "convoy_follow", anchor)
                else:
                    commands.append({"id": mid, "facing": mouse["facing"]})
                    reserved_end_cells.add(pos)
                    record(mid, role, "convoy_wait", anchor, "no_checked_follow_stop")
                continue

            if mid in departure:
                route = departure[mid]
                commands.append({"id": mid, "path": [list(p) for p in route]})
                record(mid, role, "spawn_exit", route[-1])
                continue

            if mid in attacks:
                commands.append(attacks[mid])
                record(mid, role, "squad_attack", attacks[mid]["target"])
                continue

            if start_safe and mid not in outside and "DATS_FACE_THREAT" in self.flags:
                threat = approaching_threat(mouse, enemies, self.memory, balanced=balanced)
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
            if not coordinated and start_safe and not scout and not loaded_carrier and mid not in protected:
                blocked_stops = None
                if departure or "DATS_GUARD_DASH" in self.flags:
                    occupied = {
                        tuple(other["position"]) for other in (*mice, *enemies)
                        if other["id"] != mid
                    }
                    blocked_stops = reserved_end_cells | occupied
                dash_cmd = try_dash_attack(
                    mouse, enemies, self.memory, danger_cells, turn_no, reserved_stops=blocked_stops, balanced=balanced,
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
                    and not defend and "DATS_INTERCEPT" in self.flags):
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
                if (solo_probe and has_center_hint and exact_exit is None and start_safe
                        and "DATS_CARRIER_FRONTIER" in self.flags):
                    route = frontier_route(
                        pos, center, self.memory, danger_cells | next_ball_cells | occupied_now,
                        turn_no, speed, avoid_stop, self.memory.carrier_goal,
                    )
                    self.memory.carrier_goal = route[-1] if route else None
                    if route:
                        # Only the first untested cell can be probed on this turn.
                        path = safe_move_prefix(route, speed, True, self.memory, danger_cells, turn_no)
                        branch = "carrier_frontier"
                        loop_stops = set()  # Leaving a cul-de-sac requires revisiting the approach.
                if not path:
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
                if fast_scout and scout and not coins:
                    # Reach the end of visible corridors before requesting another frame.
                    visible_frontier = {
                        p for p in self.memory.walkable - self.memory.visited_positions
                        if any(q not in self.memory.walkable and q not in self.memory.walls
                               for q in ((p[0]+1,p[1]), (p[0]-1,p[1]),
                                         (p[0],p[1]+1), (p[0],p[1]-1)))
                    }
                    frontier.update(visible_frontier - claimed_targets)
                    # Keep one goal until reached, blocked, or the loop detector changes area.
                    previous = self.memory.scout_targets.get(mid)
                    if previous in visible_frontier:
                        frontier.add(previous)
                if together and scout:
                    # A single unexplored opening can serve both groups. Stops remain exclusive.
                    frontier.update(scout_targets & frontier_cells)
                if not frontier:
                    reason = "no_frontier"
                progress = scout and "DATS_SCOUT_PROGRESS" in self.flags
                trail = set(self.memory.scout_trails.get(mid, ())) if progress else None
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
                        other_route=scout_passage_plan if scout else None,
                        prefer_checked=checked_navigation and scout and not progress, recent_trail=trail,
                    )

                if path is None and scout:
                    separated = set() if together else {
                        cell for cell in frontier if all(manhattan(cell, target) >= 8 for target in scout_targets)
                    }
                    scout_center = center if has_center_hint else pos
                    previous = self.memory.scout_targets.get(mid)
                    if scout_targets and separated:
                        path = scout_route(
                            pos, separated, scout_center, self.memory, danger_cells, turn_no, speed, avoid_stop,
                            other_route=scout_passage_plan, prefer_checked=checked_navigation and not progress,
                            recent_trail=trail, previous_goal=previous,
                        )
                    if path is None and frontier:
                        path = scout_route(
                            pos, frontier, scout_center, self.memory, danger_cells, turn_no, speed, avoid_stop,
                            other_route=scout_passage_plan, stay_inward=together,
                            prefer_checked=checked_navigation and not progress,
                            recent_trail=trail, previous_goal=previous,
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
                if fast_scout and scout and not coins:
                    step_path = scout_move_prefix(path, mouse, self.memory, danger_cells, turn_no)
                else:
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

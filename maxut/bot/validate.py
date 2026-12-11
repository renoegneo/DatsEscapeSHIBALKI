def validate_order(order: dict, mice_by_id: dict, enemies: list[dict] | None = None) -> str | None:
    """Проверяет локальные условия команды до отправки на сервер."""
    mouse_id = order.get("id", order.get("mouseId"))
    mouse = mice_by_id.get(mouse_id)
    if mouse is None:
        return f"неизвестная мышь {mouse_id!r}"
    path = order.get("path", [])
    if not isinstance(path, list):
        return "path должен быть списком координат"
    # API допускает действие без пути: поворот, лечение и отзыв.
    if order.get("recall") is True:
        if len(mice_by_id) > 3:
            return "отзывать отряд можно, только если на карте осталось не более 3 мышей"
        return None if len(order) == 2 else "recall нельзя объединять с другими действиями"
    if "heal" in order:
        amount = order["heal"]
        if not isinstance(amount, int) or isinstance(amount, bool) or amount < 1:
            return "heal должен быть целым числом не меньше 1"
        if "path" in order or "facing" in order or "target" in order:
            return "лечение нельзя объединять с движением или поворотом"
        return None
    if "facing" in order:
        if order["facing"] not in {"up", "down", "left", "right"}:
            return "facing должен быть up, down, left или right"
        if path or "target" in order or "boost" in order:
            return "поворот нельзя объединять с движением или рывком"
        return None
    if not path and "target" not in order:
        return None
    previous = mouse.get("position", mouse.get("pos"))
    for index, point in enumerate(path):
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            return f"координата {index} должна содержать x и y"
        if any(not isinstance(value, int) or isinstance(value, bool) for value in point):
            return f"координата {index} должна содержать целые x и y"
        if not isinstance(previous, (list, tuple)) or len(previous) != 2:
            return "не удалось определить начальную позицию мыши"
        if any(not isinstance(value, int) or isinstance(value, bool) for value in previous):
            return "начальная позиция мыши должна содержать целые координаты"
        dx, dy = abs(point[0] - previous[0]), abs(point[1] - previous[1])
        if dx + dy != 1:
            return f"шаг {index} не соседний по одной оси: {previous} -> {point}"
        previous = point
    if "target" in order:
        visible = {enemy.get("id") for enemy in (enemies or [])
                   if mouse_id in enemy.get("seenBy", [])}
        if order["target"] not in visible:
            return f"цель рывка {order['target']!r} не видна этой мыши"
    speed = mouse.get("speed", 0)
    dash = "target" in order
    # При рывке последняя координата — клетка противника, мышь туда не входит.
    walked_steps = max(0, len(path) - 1) if dash else len(path)
    if dash:
        if not path:
            return "для рывка нужен путь до клетки цели"
        enemy_by_id = {enemy.get("id"): enemy for enemy in (enemies or [])}
        target_enemy = enemy_by_id.get(order["target"])
        if target_enemy and path[-1] != target_enemy.get("position"):
            return "последняя клетка path должна совпадать с позицией цели"
        max_dash = 8 + max(0, speed - 5) + (3 if order.get("boost") else 0)
        if walked_steps > max_dash:
            return f"длина рывка {walked_steps} больше допустимой дальности {max_dash}"
        if order.get("boost") not in (None, True, False):
            return "boost должен быть логическим значением"
        if len(path) > 1:
            before_last_step = path[-3] if len(path) >= 3 else mouse.get("position", mouse.get("pos"))
            last_step = path[-2]
            dx, dy = last_step[0] - before_last_step[0], last_step[1] - before_last_step[1]
            direction = {(0, -1): "up", (0, 1): "down", (-1, 0): "left", (1, 0): "right"}.get((dx, dy))
            if direction != mouse.get("facing"):
                return "последний шаг рывка должен совпадать с направлением головы"
        elif target_enemy:
            position = mouse.get("position", mouse.get("pos"))
            target_position = target_enemy.get("position")
            if not position or not target_position:
                return "не удалось проверить направление удара"
            dx, dy = target_position[0] - position[0], target_position[1] - position[1]
            direction = {(0, -1): "up", (0, 1): "down", (-1, 0): "left", (1, 0): "right"}.get((dx, dy))
            if direction != mouse.get("facing"):
                return "цель прямо перед мышью должна совпадать с направлением головы"
    elif len(path) > speed:
        return f"длина path {len(path)} больше speed {speed}"
    return None


def validate_orders(orders: list[dict], mice: list[dict], enemies: list[dict] | None = None) -> tuple[list[dict], list[tuple[dict, str]]]:
    mice_by_id = {mouse.get("id"): mouse for mouse in mice}
    valid, invalid, seen = [], [], set()
    for order in orders:
        mouse_id = order.get("id", order.get("mouseId"))
        reason = "больше одного приказа одной мыши" if mouse_id in seen else validate_order(order, mice_by_id, enemies)
        seen.add(mouse_id)
        (invalid if reason else valid).append((order, reason) if reason else order)
    return valid, invalid

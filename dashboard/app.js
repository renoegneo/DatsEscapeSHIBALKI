const element = id => document.getElementById(id);
const set = (id, text) => {
  const item = element(id);
  const value = String(text ?? "—");
  if (item.textContent !== value) item.textContent = value;
};
const number = Intl.NumberFormat("ru");
const formatNumber = value => typeof value === "number" ? number.format(value) : value ?? "—";
const date = Intl.DateTimeFormat("ru", {dateStyle: "short", timeStyle: "medium"});
const position = point => point ? point.join(" / ") : "—";
const canvas = element("map");
const ctx = canvas.getContext("2d");
const art = createArenaArt(ctx, () => draw());
const followScale = 38;
const minimap = element("minimap");
const overview = minimap.getContext("2d");
const layers = {rings: true, tracks: true, deaths: true, fog: true, grid: true, route: true, traps: true, loot: true, labels: true};
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const facingAngle = {up: 0, right: Math.PI / 2, down: Math.PI, left: -Math.PI / 2};

let mode = "live";
let frame;
let mouse;
let replayRecording;
let playTimer;
let requestVersion = 0;
let livePending = false;
let standings;
let eventFilter = "important";
let pinnedEvent;
let eventFeedVersion = "";
const expandedEvents = new Set();
const names = new Map();
const view = {width: 0, height: 0, x: 0, y: 0, scale: followScale, mode: "follow"};
let miniProjection;
let miniBackground;
let overviewTarget;
let wallCells = new Set();
let visibleCells = new Set();
let mapItems = new Map();
let scheduledDraw = null;
let animationTime = 0;
let movement = new Map();
let cameraMotion;
const svgNamespace = "http://www.w3.org/2000/svg";
const equipmentTypes = {boots: ["boots", "Сапоги"], armors: ["armor", "Броня"], caps: ["cap", "Кепка"], belts: ["belt", "Пояс"]};
const lootTypes = {...equipmentTypes, coins: ["coin", "Монета"], cheese: ["cheese", "Сыр"], bags: ["bag", "Мешок"]};
const trapTypes = {ball: ["ball", "Катящийся шар"], hatch: ["portal", "Люк"], teleport: ["portal", "Телепорт"]};

async function get(url) {
  const response = await fetch(url, {cache: "no-store"});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? "Не удалось прочитать данные.");
  return data;
}

function project([x, y]) {
  return [(x - view.x) * view.scale + view.width / 2, (y - view.y) * view.scale + view.height / 2];
}

function overviewView() {
  if (!frame) return;
  const points = [
    ...frame.terrain, ...frame.mice.map(item => item.position),
    ...frame.enemy.map(item => item.position), ...frame.traps.map(item => item.position),
    ...Object.values(frame.orders).flatMap(order => order.path ?? []),
    ...Object.values(frame.results).map(result => result.position),
  ].filter(Boolean);
  if (!points.length) return;
  let [minX, minY] = points[0];
  let maxX = minX, maxY = minY;
  for (const [x, y] of points) {
    minX = Math.min(minX, x);
    minY = Math.min(minY, y);
    maxX = Math.max(maxX, x);
    maxY = Math.max(maxY, y);
  }
  return {
    x: (minX + maxX) / 2,
    y: (minY + maxY) / 2,
    scale: Math.max(.15, Math.min(27, (view.width - 46) / (maxX - minX + 2),
      (view.height - 46) / (maxY - minY + 2))),
  };
}

const lerp = (from, to, progress) => from + (to - from) * progress;
const ease = progress => progress * progress * (3 - 2 * progress);
const progressAt = (motion, time) => Math.min(1, Math.max(0, (time - motion.start) / motion.duration));
const samePoint = (a, b) => a?.[0] === b?.[0] && a?.[1] === b?.[1];

function requestDraw() {
  if (scheduledDraw !== null) return;
  scheduledDraw = requestAnimationFrame(time => {
    scheduledDraw = null;
    draw(time);
  });
}

function moveCamera(target, duration = 200) {
  if (!target) return;
  if (reducedMotion.matches) {
    cameraMotion = undefined;
    Object.assign(view, target);
  } else {
    const {x, y, scale} = view;
    cameraMotion = {start: performance.now(), duration, from: {x, y, scale}, target};
  }
  requestDraw();
}

function sampleMouse(member, time = animationTime) {
  const motion = movement.get(member.id);
  const facing = facingAngle[member.facing] ?? 0;
  if (!motion) return {position: member.position, facing};
  const progress = progressAt(motion, time);
  if (progress === 1) {
    movement.delete(member.id);
    return {position: member.position, facing};
  }
  const step = progress * (motion.points.length - 1);
  const index = Math.floor(step);
  const from = motion.points[index], to = motion.points[index + 1];
  return {
    position: [lerp(from[0], to[0], step - index), lerp(from[1], to[1], step - index)],
    facing: motion.facing + motion.rotation * ease(progress),
  };
}

function trackMovement(next, sequential) {
  const nextMovement = new Map();
  if (sequential && !reducedMotion.matches) {
    const start = performance.now();
    const duration = mode === "live" ? 265 : Math.min(220, 420 / Number(element("speed").value));
    const prior = new Map([...frame.mice, ...frame.enemy].map(member => [member.id, member]));
    const forward = next.turn > frame.turn;
    const receipt = forward ? next : frame;
    const teleported = new Set(receipt.events.filter(event => event.turn === receipt.turn && event.type === "teleport")
      .map(event => event.mouse));
    for (const member of [...next.mice, ...next.enemy]) {
      const previous = prior.get(member.id);
      if (!member.position || !previous?.position || teleported.has(member.id) ||
          (member.hp != null && member.hp <= 0)) continue;
      const sampled = sampleMouse(previous, start);
      const facing = facingAngle[member.facing] ?? sampled.facing;
      const rotation = Math.atan2(Math.sin(facing - sampled.facing), Math.cos(facing - sampled.facing));
      const plan = forward ? member.walked ?? frame.orders[member.id]?.path ?? []
        : previous.walked ?? next.orders[member.id]?.path ?? [];
      const dispatch = forward ? frame : next;
      const result = dispatch.results[member.id];
      const destination = forward ? member.position : previous.position;
      const confirmed = result?.observedTurn === receipt.turn && Number.isInteger(result.steps) &&
        samePoint(plan[result.steps - 1], destination);
      const reached = confirmed ? result.steps - 1 : plan.findIndex(point => samePoint(point, destination));
      const distance = Math.abs(member.position[0] - previous.position[0]) +
        Math.abs(member.position[1] - previous.position[1]);
      const known = reached < 0 ? [member.position] : forward ? plan.slice(0, reached + 1)
        : [member.position, ...plan.slice(0, reached)].reverse();
      const route = distance ? known : [];
      const steps = [previous.position, ...route];
      const continuous = steps.every((point, index) => index === 0 ||
        Math.abs(point[0] - steps[index - 1][0]) + Math.abs(point[1] - steps[index - 1][1]) <= 1);
      if (!continuous || (!distance && !rotation && samePoint(sampled.position, previous.position))) continue;
      const points = samePoint(sampled.position, previous.position) ? steps : [sampled.position, ...steps];
      if (points.length === 1) points.push(member.position);
      nextMovement.set(member.id, {start, duration, points, facing: sampled.facing, rotation});
    }
  }
  movement = nextMovement;
}

function dot(point, radius, color, outline = false) {
  if (!point) return;
  const [x, y] = project(point);
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, 2 * Math.PI);
  ctx.lineWidth = 2;
  if (outline) {
    ctx.strokeStyle = color;
    ctx.stroke();
  } else {
    ctx.fillStyle = color;
    ctx.fill();
  }
}

function draw(time = performance.now()) {
  animationTime = time;
  const selected = frame?.mice.find(item => item.id === mouse);
  if (cameraMotion) {
    const {from, target} = cameraMotion;
    const progress = progressAt(cameraMotion, time);
    const smooth = ease(progress);
    view.x = lerp(from.x, target.x, smooth);
    view.y = lerp(from.y, target.y, smooth);
    view.scale = 1 / lerp(1 / from.scale, 1 / target.scale, smooth);
    if (progress === 1) cameraMotion = undefined;
  } else if (view.mode === "arena") {
    Object.assign(view, arenaView());
  } else if (view.mode === "overview") {
    Object.assign(view, overviewTarget ??= overviewView());
  } else if (view.mode === "follow") {
    const target = (selected ? sampleMouse(selected).position : null) ?? frame?.roster.find(item => item.id === mouse)?.position
      ?? frame?.mice[0]?.position;
    if (target) [view.x, view.y] = target;
    else Object.assign(view, overviewTarget ??= overviewView());
  }
  const {width, height, scale} = view;
  ctx.clearRect(0, 0, width, height);
  const [originX, originY] = project([0, 0]);
  const grid = scale * Math.max(1, Math.ceil(24 / scale));
  ctx.beginPath();
  ctx.strokeStyle = "#202b2e";
  ctx.lineWidth = 1;
  for (let x = ((originX - scale / 2) % grid + grid) % grid; x < width; x += grid) {
    ctx.moveTo(x, 0);
    ctx.lineTo(x, height);
  }
  for (let y = ((originY - scale / 2) % grid + grid) % grid; y < height; y += grid) {
    ctx.moveTo(0, y);
    ctx.lineTo(width, y);
  }
  if (layers.grid && !compactMap()) ctx.stroke();
  canvas.parentElement.classList.toggle("wide", compactMap());
  set("coordinates", frame ? position(view.mode === "arena" && atlasCenter() || [Math.round(view.x), Math.round(view.y)]) : "X / Y");
  if (!frame) return;
  const size = scale > 5 ? scale - (layers.grid ? .8 : 0) : Math.max(1, scale);
  drawRings();
  drawAtlasFloor();
  const walls = [];
  if (!compactMap() || !frame.atlas) for (const [x, y, kind] of frame.terrain) {
    const [px, py] = project([x, y]);
    if (px < -scale || py < -scale || px > width + scale || py > height + scale) continue;
    const active = !layers.fog || visibleCells.has([x, y].join(","));
    const left = px - size / 2, top = py - size / 2;
    if (kind === "wall") {
      walls.push([left, top, active, !wallCells.has([x + 1, y].join(",")), !wallCells.has([x, y + 1].join(","))]);
    } else art.tile(left, top, size, scale, false, active);
  }
  for (const [left, top, active, edgeRight, edgeBelow] of walls) {
    art.tile(left, top, size, scale, true, active, edgeRight, edgeBelow);
  }
  drawAtlasMarks();
  const iconSize = Math.max(3, Math.min(16, scale * .29));
  for (const trap of layers.traps ? frame.traps : []) {
    if (!trap.position) continue;
    const [x, y] = project(trap.position);
    art.trap(trap, x, y, iconSize);
  }
  if (layers.loot) {
    for (const [kind, items] of Object.entries(frame.loot)) {
      for (const item of items) art.loot(kind, ...project(item.position ?? item), iconSize * .9);
    }
  }
  const path = frame.orders[mouse]?.path ?? [];
  if (layers.route && selected?.position && path.length) {
    ctx.beginPath();
    ctx.moveTo(...project(sampleMouse(selected).position));
    for (const point of path) ctx.lineTo(...project(point));
    ctx.strokeStyle = "#79b9ff";
    ctx.lineWidth = Math.max(2, Math.min(scale * .09, 4));
    ctx.lineCap = "round";
    ctx.setLineDash([Math.max(5, scale * .32), Math.max(4, scale * .18)]);
    ctx.stroke();
    ctx.setLineDash([]);
    art.arrow(...project(path.at(-1)), ...project(path.at(-2) ?? selected.position), iconSize * .91);
  }
  for (const enemy of frame.enemy) {
    if (!enemy.position) continue;
    const visual = sampleMouse(enemy);
    if (compactMap()) { dot(visual.position, 3, "#ff5178"); continue; }
    art.mouse(enemy, ...project(visual.position), scale, "enemy", false, visual.facing);
  }
  for (const member of frame.mice) {
    if (!member.position) continue;
    const visual = sampleMouse(member);
    const [x, y] = project(visual.position);
    if (compactMap()) {
      dot(visual.position, 3.5, "#64f4d4");
      if (member.id === mouse) dot(visual.position, 7, "#ffcf73", true);
      continue;
    }
    art.mouse(member, x, y, scale, "own", member.id === mouse, visual.facing);
    if (!layers.labels || scale < 13) continue;
    const radius = Math.max(8, Math.min(23, scale * .52));
    ctx.font = "600 11px Consolas, monospace";
    ctx.textAlign = "center";
    ctx.lineJoin = "round";
    ctx.strokeStyle = "#0b121e";
    ctx.lineWidth = 3;
    ctx.fillStyle = "#dceeff";
    ctx.strokeText(names.get(member.id) ?? "", x, y - radius - 5);
    ctx.fillText(names.get(member.id) ?? "", x, y - radius - 5);
    ctx.fillStyle = "#26384d";
    ctx.fillRect(x - 10, y + radius + 2, 20, 2);
    ctx.fillStyle = "#7de5bc";
    ctx.fillRect(x - 10, y + radius + 2, 20 * Math.max(0, Math.min(1, (member.hp ?? 0) / 100)), 2);
    if (member.id === mouse && member.pocket?.coins > 0 && scale >= 24) {
      const badgeX = x + radius * .9, badgeY = y - radius * .7;
      art.loot("coins", badgeX, badgeY, 7);
      ctx.fillStyle = "#392b15";
      ctx.font = "bold 8px Consolas, monospace";
      ctx.fillText(member.pocket.coins, badgeX, badgeY + 2.5);
    }
  }
  if (layers.route) dot(frame.results[mouse]?.position, Math.max(7, Math.min(23, scale * .52)), "#ffda80", true);
  if (pinnedEvent?.position) {
    const [x, y] = project(pinnedEvent.position);
    const side = Math.max(14, scale);
    ctx.fillStyle = "#ffc97036";
    ctx.fillRect(x - side / 2, y - side / 2, side, side);
    ctx.strokeStyle = "#ffc970";
    ctx.lineWidth = 2;
    ctx.strokeRect(x - side / 2, y - side / 2, side, side);
  }
  if (!compactMap()) drawMinimap();
  if (movement.size || cameraMotion) requestDraw();
}

function drawMinimap() {
  const width = minimap.clientWidth, height = minimap.clientHeight;
  if (!width || !height) return;
  const ratio = window.devicePixelRatio || 1;
  if (minimap.width !== Math.round(width * ratio) || minimap.height !== Math.round(height * ratio)) {
    minimap.width = Math.round(width * ratio);
    minimap.height = Math.round(height * ratio);
    miniBackground = undefined;
  }
  overview.setTransform(ratio, 0, 0, ratio, 0, 0);
  overview.clearRect(0, 0, width, height);
  if (!frame?.terrain.length) return;
  if (!miniBackground) prepareMinimap(width, height, ratio);
  overview.drawImage(miniBackground, 0, 0, width, height);
  const {scale, x0, y0} = miniProjection;
  const boundsWidth = Math.max(4, view.width * scale / view.scale);
  const boundsHeight = Math.max(4, view.height * scale / view.scale);
  overview.strokeStyle = "#a5d5ff";
  overview.strokeRect(x0 + view.x * scale - boundsWidth / 2, y0 + view.y * scale - boundsHeight / 2,
    boundsWidth, boundsHeight);
}

function prepareMinimap(width, height, ratio) {
  miniBackground = document.createElement("canvas");
  miniBackground.width = minimap.width;
  miniBackground.height = minimap.height;
  const background = miniBackground.getContext("2d");
  background.setTransform(ratio, 0, 0, ratio, 0, 0);
  let [minX, minY] = frame.terrain[0];
  let maxX = minX, maxY = minY;
  for (const [x, y] of frame.terrain) {
    minX = Math.min(minX, x);
    minY = Math.min(minY, y);
    maxX = Math.max(maxX, x);
    maxY = Math.max(maxY, y);
  }
  const scale = Math.max(.01, Math.min((width - 12) / (maxX - minX + 2), (height - 12) / (maxY - minY + 2)));
  const x0 = (width - (minX + maxX) * scale) / 2;
  const y0 = (height - (minY + maxY) * scale) / 2;
  miniProjection = {scale, x0, y0};
  for (const [x, y, kind] of frame.terrain) {
    background.fillStyle = kind === "wall" ? "#3c5571" : "#263b50";
    background.fillRect(x0 + x * scale, y0 + y * scale, Math.max(1, scale), Math.max(1, scale));
  }
}

function camera(mode) {
  view.mode = mode;
  element("follow").setAttribute("aria-pressed", String(mode === "follow"));
  element("arena-fit").setAttribute("aria-pressed", String(mode === "arena"));
  element("fit").setAttribute("aria-pressed", String(mode === "overview"));
}

function iconNode(name) {
  const svg = document.createElementNS(svgNamespace, "svg");
  const use = document.createElementNS(svgNamespace, "use");
  svg.setAttribute("class", "hud-icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#icon-" + name);
  svg.append(use);
  return svg;
}

function statChip(icon, label, value, tone = "") {
  const chip = document.createElement("span");
  const name = document.createElement("span");
  chip.className = "stat-chip " + tone;
  chip.title = label;
  name.className = "sr-only";
  name.textContent = label + " ";
  chip.append(iconNode(icon), name, String(value));
  return chip;
}

function cargoValue(mouse, kind) {
  const amount = mouse?.pocket?.[kind];
  if (amount == null) return "—";
  if (typeof mouse.equipment?.belt !== "number") return String(amount);
  const base = kind === "coins" ? 5 : 2;
  return amount + "/" + (base + (mouse.equipment.belt > 0 ? 2 : 0));
}

function selectMouse(id) {
  const previous = mouse;
  mouse = id;
  clearEventPin();
  renderMouse();
  updateDepth();
  renderEvents();
  const target = frame?.roster.find(item => item.id === mouse)?.position;
  if (view.mode === "follow" && previous !== mouse && target) {
    moveCamera({x: target[0], y: target[1], scale: view.scale}, 220);
  } else draw();
}

function renderMouseSummary(ids, current) {
  const select = element("summary-mouse");
  const options = [...ids].map(id => [names.get(id), id]);
  const version = JSON.stringify(options);
  if (select.dataset.version !== version) {
    fillOptions(select, options, mouse);
    select.dataset.version = version;
  }
  if (mouse) select.value = mouse;
  const last = current ? null : frame?.roster.find(item => item.id === mouse);
  const member = current ?? last;
  set("summary-position", position(member?.position));
  set("summary-hp", member?.hp);
  set("summary-cheese", cargoValue(member, "cheese"));
  set("summary-coins", cargoValue(member, "coins"));
  set("summary-alive", frame?.history.at(-1)?.mice);
  set("summary-mouse-status", last ? "Последние данные · ход " + last.seenTurn :
    mouse && !current ? "Позиции в записи нет" : "");
}

function renderMouse() {
  const list = element("mice");
  const ids = new Set([
    ...(frame?.mice.map(item => item.id) ?? []),
    ...(frame?.roster.map(item => item.id) ?? []),
    ...Object.keys(frame?.orders ?? {}),
    ...(pinnedEvent?.mouse ? [pinnedEvent.mouse] : []),
  ]);
  if (!ids.has(mouse)) mouse = ids.values().next().value;
  const liveMice = frame?.mice ?? [];
  for (const member of frame?.roster ?? []) {
    if (!names.has(member.id)) names.set(member.id, "Мышь " + (names.size + 1));
  }
  set("mouse-count", frame ? "На карте " + liveMice.length : "Нет данных");
  const focused = list.contains(document.activeElement) ? document.activeElement.dataset.mouse : null;
  const buttons = [];
  for (const id of ids) {
    if (!names.has(id)) names.set(id, "Мышь " + (names.size + 1));
    const present = liveMice.find(item => item.id === id);
    const member = present ?? frame.roster.find(item => item.id === id);
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.mouse = id;
    button.title = id;
    button.classList.toggle("absent", !present || present.hp <= 0);
    button.setAttribute("aria-pressed", String(mouse === id));
    const label = document.createElement("span");
    label.textContent = names.get(id);
    const hint = document.createElement("small");
    hint.textContent = member?.hp == null ? id.slice(0, 8) : member.hp + " HP";
    const health = document.createElement("span");
    const bar = document.createElement("i");
    health.className = "hp-track";
    bar.style.width = Math.max(0, Math.min(100, member?.hp ?? 0)) + "%";
    health.append(bar);
    const detail = document.createElement("small");
    detail.className = "mouse-foot";
    detail.textContent = present ? position(present.position)
      : member ? "Последний кадр · ход " + member.seenTurn : "Запись в журнале";
    const chips = document.createElement("span");
    chips.className = "mouse-chips";
    if (member) {
      chips.append(statChip("coin", "Монеты", cargoValue(member, "coins"), "gold"),
        statChip("cheese", "Сыр", cargoValue(member, "cheese"), "gold"));
      if (member.dashCooldown != null) {
        chips.append(statChip("dash", member.dashCooldown === 0 ? "Рывок готов" : "Ходов до рывка",
          member.dashCooldown === 0 ? "✓" : member.dashCooldown, member.dashCooldown === 0 ? "ready" : ""));
      }
      for (const [icon, label] of Object.values(equipmentTypes)) {
        const value = member.equipment?.[icon];
        chips.append(statChip(icon, label, value == null ? "?" : value ? "✓" : "—", value ? "ready" : ""));
      }
      if (member.speed != null) chips.append(statChip("speed", "Скорость, клеток за ход", member.speed));
    }
    button.append(label, hint, health, detail, chips);
    button.addEventListener("click", () => selectMouse(id));
    buttons.push(button);
  }
  list.replaceChildren(...buttons);
  if (focused) buttons.find(button => button.dataset.mouse === focused)?.focus({preventScroll: true});
  const member = liveMice.find(item => item.id === mouse);
  renderMouseSummary(ids, member);
  const order = frame?.orders[mouse];
  const result = frame?.results[mouse];
  set("position", position(member?.position));
  set("hp", member?.hp);
  set("cheese", cargoValue(member, "cheese"));
  set("coins", cargoValue(member, "coins"));
  set("order", order ? [
    order.path?.length ? "Шагов " + order.path.length : "",
    ...Object.keys(order).filter(key => !["id", "mouseId", "path"].includes(key)),
  ].filter(Boolean).join(" · ") || "Без маршрута" : null);
  set("outcome", result?.reason === "missing_from_moves" ? "В ответе арены нет результата для мыши" : result ? [
    result.completed ? "Выполнено" : "Не завершено",
    result.steps == null ? "" : result.steps + " / " + (result.requested ?? order?.path?.length ?? "—") + " шаг.",
  ].filter(Boolean).join(" · ") : order ? "Результат пока не получен" : null);
  set("reason", result?.reason === "missing_from_moves" ? null : (eventNames[result?.reason] ?? result?.reason));
  set("destination", result?.position ? position(result.position) + " · ход " + result.observedTurn : null);
}

function listDetails(id, values, empty) {
  element(id).replaceChildren(...(values.length ? values : [empty]).map(value => {
    const li = document.createElement("li");
    if (value instanceof Node) li.append(value);
    else li.textContent = value;
    return li;
  }));
}

const eventNames = {
  wall: "Стена", collision: "Столкновение", spawn: "Граница спавна",
  hatch: "Люк", teleport: "Телепорт", ball: "Шар", dead: "Гибель мыши",
  trap: "Ловушка", occupied: "Клетка занята",
};

const stopText = {
  wall: "упёрлась в стену", collision: "столкнулась с другой мышью",
  spawn: "остановилась на границе спавна", trap: "остановилась из-за ловушки",
  dead: "не смогла продолжить после гибели", occupied: "остановилась перед занятой клеткой",
};

function eventLabel(event) {
  const actor = names.get(event.mouse) ?? (event.mouse ? "Мышь " + event.mouse.slice(0, 6) : "Мышь");
  if (event.kind === "death") return actor + " погибла";
  if (event.kind === "trap") {
    const actions = {hatch: "попала в люк", teleport: "попала в телепорт", ball: "попала под катящийся шар"};
    return actor + " " + (actions[event.type] ?? "активировала ловушку");
  }
  return actor + " " + (stopText[event.type] ?? "остановилась");
}

function eventDetail(event) {
  const parts = [];
  if (event.kind === "death") {
    const causes = {ball: "катящийся шар", hatch: "люк", trap: "ловушка, тип не указан"};
    parts.push(causes[event.cause] ? "Причина гибели: " + causes[event.cause] : "Причина гибели неизвестна");
    if (event.sameTurnHit === "ball") parts.push("В том же ходу: попадание под шар");
    if (event.sameTurnHit === "hatch") parts.push("В том же ходу: попадание в люк");
  }
  if (event.steps != null && event.requested != null) {
    parts.push("Пройдено " + event.steps + " из " + event.requested + " шагов");
  } else if (event.steps != null) parts.push("Пройдено шагов " + event.steps);
  if (event.kind === "stop" && !stopText[event.type]) parts.push("Причина в логе · " + event.type);
  if (event.position) parts.push("Клетка " + position(event.position));
  if (event.sentTurn != null) parts.push("Команда с хода " + event.sentTurn);
  return parts.join(" · ");
}

function groupEvents(events) {
  const groups = [];
  const latest = new Map();
  for (const event of [...events].reverse()) {
    const previous = event.mouse ? latest.get(event.mouse) : null;
    const last = previous?.at(-1);
    if (event.kind === "stop" && last?.kind === "stop" &&
        event.type === last.type && event.turn === last.turn + 1) {
      previous.push(event);
    } else {
      const group = [event];
      groups.push(group);
      if (event.mouse) latest.set(event.mouse, group);
    }
  }
  return groups.sort((a, b) => b.at(-1).turn - a.at(-1).turn);
}

function clearEventPin() {
  pinnedEvent = undefined;
  element("event-jump").hidden = true;
}

async function goToEvent(event) {
  const recording = frame.recording;
  if (mode === "replay" && Number.isInteger(event.index) && event.index !== frame.index) {
    stopPlayback();
    if (!await loadFrame(recording, event.index) || frame.recording !== recording) return;
  }
  pinnedEvent = event;
  if (event.mouse) mouse = event.mouse;
  if (event.position) {
    cameraMotion = undefined;
    [view.x, view.y] = event.position;
    view.scale = Math.max(view.scale, 22);
    camera("free");
  }
  set("event-jump", "Ход " + event.turn + (event.position ? " · " + position(event.position) : "") +
    (mode === "live" && event.turn !== frame.turn ? " · на текущей карте" : ""));
  element("event-jump").hidden = false;
  renderMouse();
  updateDepth();
  renderEvents();
  draw();
  if (matchMedia("(max-width: 850px)").matches) canvas.scrollIntoView({block: "center"});
}

function eventButton(event) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "event-button " + event.kind + "-event";
  button.dataset.event = [event.turn, event.mouse, event.kind, event.type, event.position].join("|");
  const heading = document.createElement("strong");
  heading.textContent = eventLabel(event);
  button.append(heading);
  const description = eventDetail(event);
  if (description) {
    const detail = document.createElement("span");
    detail.textContent = description;
    button.append(detail);
  }
  button.title = mode === "replay" ? "Открыть ход на карте" : "Показать на текущей карте";
  button.onclick = () => goToEvent(event);
  return button;
}

function renderEvents() {
  if (!frame) return;
  const filter = eventFilter;
  const available = frame.events ?? [];
  const recordedTraps = new Set(available.filter(event => event.kind === "trap")
    .map(event => [event.turn, event.mouse].join("|")));
  const events = available.filter(event => filter === "all" ||
    (filter === "important" ? event.kind !== "stop" || (event.type === "trap" &&
      !recordedTraps.has([event.turn, event.mouse].join("|"))) : Boolean(mouse) && mouse === event.mouse));
  set("event-count", (frame.eventsLimited ? "Последних: " : "") + events.length);
  const version = JSON.stringify([frame.recording, mode, filter, events, [...names]]);
  if (version === eventFeedVersion) return;
  eventFeedVersion = version;
  const list = element("events");
  const offset = list.scrollTop;
  const focused = list.contains(document.activeElement) ? document.activeElement.dataset.event : null;
  const rows = [];
  let lastTurn = null;
  for (const group of groupEvents(events)) {
    const latest = group.at(-1);
    if (latest.turn !== lastTurn) {
      const turn = document.createElement("li");
      turn.className = "event-turn";
      turn.textContent = "Ход " + latest.turn;
      rows.push(turn);
      lastTurn = latest.turn;
    }
    const row = document.createElement("li");
    if (group.length === 1) {
      row.append(eventButton(latest));
    } else {
      const detail = document.createElement("details");
      const summary = document.createElement("summary");
      const key = [frame.recording, latest.mouse, latest.type, group[0].turn].join("|");
      summary.textContent = eventLabel(latest) + " · " + group.length + " подряд";
      detail.open = expandedEvents.has(key);
      detail.ontoggle = () => detail.open ? expandedEvents.add(key) : expandedEvents.delete(key);
      detail.append(summary);
      for (const event of [...group].reverse()) {
        const entry = eventButton(event);
        entry.firstChild.textContent = "Ход " + event.turn + " · " + eventLabel(event);
        detail.append(entry);
      }
      row.append(detail);
    }
    rows.push(row);
  }
  if (!rows.length) {
    const empty = document.createElement("li");
    empty.className = "event-empty";
    empty.textContent = filter === "important" ? "Ловушек и подтверждённых потерь пока нет" :
      filter === "mouse" ? "У выбранной мыши пока нет событий" : "Событий за просмотренные ходы нет";
    rows.push(empty);
  }
  list.replaceChildren(...rows);
  list.scrollTop = offset;
  if (focused) [...list.querySelectorAll("[data-event]")].find(button => button.dataset.event === focused)
    ?.focus({preventScroll: true});
}

function renderActivity(data) {
  renderEvents();
  set("enemy-count", data.enemy.length + " видно");
  listDetails("enemies", data.enemy.map(enemy => [
    enemy.id?.slice(0, 8), position(enemy.position), enemy.hp == null ? "" : enemy.hp + " HP",
  ].filter(Boolean).join(" · ")), "Противников не видно");

  const graphs = [
    ["points", "Игровые очки", "#79b9ff"], ["mice", "Мышей в строю", "#7de5bc"],
    ["coins", "Монет при себе", "#f8c76f"], ["cells", "Разведано клеток", "#cd98ff"],
    ["arenaMs", "Ответ арены, мс", "#f6a183"],
  ];
  element("charts").replaceChildren(...graphs.flatMap(([key, label, color]) => {
    const series = data.history.filter(sample => Number.isFinite(sample[key]));
    if (!series.length) return [];
    const chart = document.createElement("div");
    chart.className = "chart";
    const heading = document.createElement("span");
    heading.textContent = label;
    const current = document.createElement("strong");
    current.textContent = number.format(series.at(-1)[key]);
    const plot = document.createElement("canvas");
    plot.width = 260;
    plot.height = 32;
    plot.setAttribute("aria-hidden", "true");
    chart.append(heading, current, plot);
    const brush = plot.getContext("2d");
    brush.strokeStyle = "#304158";
    brush.beginPath();
    brush.moveTo(3, 29);
    brush.lineTo(257, 29);
    brush.stroke();
    const max = Math.max(1, ...series.map(sample => sample[key]));
    const start = series[0].turn, duration = Math.max(1, series.at(-1).turn - start);
    brush.strokeStyle = color;
    brush.fillStyle = color;
    brush.beginPath();
    let x = 3, y = 29;
    for (const [index, sample] of series.entries()) {
      x = 3 + (sample.turn - start) * 254 / duration;
      y = 28 - 25 * sample[key] / max;
      if (index) brush.lineTo(x, y);
      else brush.moveTo(x, y);
    }
    brush.stroke();
    brush.beginPath();
    brush.arc(x, y, 2.5, 0, Math.PI * 2);
    brush.fill();
    return [chart];
  }));
}

function updateTransport() {
  const replay = mode === "replay" && frame?.recording === replayRecording;
  element("previous").disabled = !replay || frame.index === 0;
  element("next").disabled = !replay || frame.index === frame.count - 1;
  element("seek").disabled = !replay;
  element("play").disabled = !replay || frame.count < 2;
  element("speed").disabled = !replay;
}

function indexMapItems(data) {
  const items = new Map();
  function add(point, type, layer) {
    if (!Array.isArray(point)) return;
    const key = point.join(",");
    if (!items.has(key)) items.set(key, []);
    items.get(key).push({type, layer});
  }
  for (const [kind, entries] of Object.entries(data.loot)) {
    if (lootTypes[kind]) for (const entry of entries) add(entry.position ?? entry, lootTypes[kind], "loot");
  }
  for (const trap of data.traps) {
    const type = trapTypes[trap.type] ?? ["portal", "Ловушка"];
    add(trap.position, type, "traps");
  }
  for (const [x,y,t,id,cause] of data.atlas?.deaths ?? []) {
    const label = !cause || cause === "dead" ? "Причина неизвестна" : eventNames[cause] ?? cause;
    add([x,y], ["dash", "Гибель · ход " + t + " · " + label], "deaths");
  }
  for (const [x,y,t,kind] of data.atlas?.traps ?? []) {
    add([x,y], ["portal", (eventNames[kind] ?? "Ловушка") + " · ход " + t], "traps");
  }
  return items;
}

function showMapItem(event) {
  const tip = element("map-item");
  const box = canvas.getBoundingClientRect();
  const x = event.clientX - box.left, y = event.clientY - box.top;
  const gridX = Math.round(view.x + (x - view.width / 2) / view.scale);
  const gridY = Math.round(view.y + (y - view.height / 2) / view.scale);
  let key = [gridX, gridY].join(",");
  if (compactMap() && frame?.atlas) {
    let nearest = 6;
    for (const p of [...(layers.deaths ? frame.atlas.deaths : []), ...(layers.traps ? frame.atlas.traps : [])]) {
      const [px,py] = project(p), delta = Math.hypot(px-x,py-y);
      if (delta < nearest) { nearest=delta; key=p.slice(0,2).join(","); }
    }
  }
  const hits = (mapItems.get(key) ?? []).filter(item => layers[item.layer]);
  if (!hits.length) {
    tip.hidden = true;
    return;
  }
  if (tip.hidden || tip.dataset.position !== key) {
    tip.replaceChildren(...hits.map(({type: [icon, name]}) => {
      const row = document.createElement("div");
      row.append(iconNode(icon), name);
      return row;
    }));
    tip.dataset.position = key;
  }
  tip.hidden = false;
  tip.style.left = Math.max(4, Math.min(x + 13, view.width - tip.offsetWidth - 4)) + "px";
  tip.style.top = Math.max(4, Math.min(y + 13, view.height - tip.offsetHeight - 4)) + "px";
}

function display(data, animate = false) {
  const sameRecording = frame?.recording === data.recording && frame?.round === data.round;
  const sequential = sameRecording && Math.abs(data.index - frame.index) === 1 &&
    Math.abs(data.turn - frame.turn) === 1;
  if (!sameRecording) {
    view.scale = followScale;
    cameraMotion = undefined;
    names.clear();
    expandedEvents.clear();
    camera(data.atlas?.size ? "arena" : "overview");
  }
  if (pinnedEvent && (frame?.recording !== data.recording || mode === "replay" && data.index !== frame?.index)) {
    clearEventPin();
  }
  if (!sameRecording || data.index !== frame.index) trackMovement(data, animate && sequential);
  if (!sequential && sameRecording && data.index !== frame.index && view.mode === "follow") cameraMotion = undefined;
  frame = data;
  miniBackground = undefined;
  overviewTarget = undefined;
  mapItems = indexMapItems(data);
  element("map-item").hidden = true;
  wallCells = new Set(data.terrain.filter(([, , kind]) => kind === "wall")
    .map(([x, y]) => [x, y].join(",")));
  visibleCells = new Set(data.visible.map(point => point.join(",")));
  set("round", data.round);
  set("turn", data.turn);
  set("explored", number.format(data.terrain.length));
  const current = data.history.at(-1);
  set("recorded-turns", data.count);
  set("alive", current?.mice);
  set("total-coins", current?.coins);
  set("next-turn-in", data.nextTurnIn == null ? null : number.format(data.nextTurnIn) + " с");
  set("command-status", data.status == null ? null : "HTTP " + data.status);
  set("map-time", date.format(new Date(data.updatedAt)));
  element("map-time").title = "Время изменения raw.jsonl.gz";
  set("map-status", mode === "live" ? "Последний доступный кадр · автообновление" : data.recording);
  element("map-empty").hidden = true;
  element("seek").max = data.count - 1;
  element("seek").value = data.index;
  updateTransport();
  set("frame-counter", (data.index + 1) + " / " + data.count);
  renderMouse();
  updateDepth();
  set("map-hud", "Ход " + data.turn + "  ·  До центра " + element("distance-now").textContent +
    "  ·  В строю " + data.mice.length);
  renderActivity(data);
  draw();
  renderStats();
}

async function loadFrame(recording, index, animate = mode === "live") {
  const version = ++requestVersion;
  const query = new URLSearchParams();
  if (recording) query.set("recording", recording);
  if (index !== undefined) query.set("index", index);
  try {
    const data = await get("/api/frame?" + query);
    if (version !== requestVersion) return;
    if (mode !== "live" || !frame || frame.recording !== data.recording ||
        frame.turn !== data.turn || frame.updatedAt !== data.updatedAt ||
        JSON.stringify(frame.orders) !== JSON.stringify(data.orders) ||
        JSON.stringify(frame.results) !== JSON.stringify(data.results) ||
        JSON.stringify(frame.events) !== JSON.stringify(data.events)) display(data, animate);
    else set("map-status", "Последний доступный кадр · автообновление");
    return true;
  } catch (error) {
    if (version !== requestVersion) return;
    stopPlayback();
    set("map-status", error.message);
    element("map-empty").hidden = Boolean(frame);
  }
}

async function tickLive() {
  if (mode !== "live" || livePending) return;
  livePending = true;
  try {
    await loadFrame();
  } finally {
    livePending = false;
  }
}

function fillOptions(select, options, value) {
  select.replaceChildren(...options.map(([label, id]) => new Option(label, id)));
  if (value) select.value = value;
  select.disabled = !options.length;
}

async function setMode(next) {
  if (mode === next) return;
  stopPlayback();
  clearEventPin();
  const version = ++requestVersion;
  mode = next;
  element("live").setAttribute("aria-pressed", String(next === "live"));
  element("replay").setAttribute("aria-pressed", String(next === "replay"));
  element("replay-controls").hidden = next !== "replay";
  updateTransport();
  renderEvents();
  draw();
  if (next === "live") {
    await loadFrame();
    return;
  }
  try {
    const recordings = await get("/api/recordings");
    if (version !== requestVersion) return;
    const selected = recordings.find(item => item.id === replayRecording) ?? recordings[0];
    fillOptions(element("recording"), recordings.map(item => [item.id + " · " + item.count, item.id]), selected?.id);
    replayRecording = selected?.id;
    if (selected) await loadFrame(selected.id, 0);
    else set("map-status", "Нет доступных записей.");
  } catch (error) {
    if (version === requestVersion) set("map-status", error.message);
  }
}

function stopPlayback() {
  clearTimeout(playTimer);
  playTimer = undefined;
  set("play", "▶");
  element("play").setAttribute("aria-label", "Воспроизвести");
  element("play").setAttribute("aria-pressed", "false");
}

function schedulePlayback() {
  playTimer = setTimeout(async () => {
    const timer = playTimer;
    if (mode !== "replay" || !frame || frame.index >= frame.count - 1) {
      stopPlayback();
      return;
    }
    await loadFrame(replayRecording, frame.index + 1, true);
    if (playTimer === timer) schedulePlayback();
  }, 500 / Number(element("speed").value));
}

function renderStats() {
  if (!standings) return;
  const select = element("stats-round");
  const active = select.value;
  const option = standings.rounds.find(item => item.id === active) ?? standings.rounds[0];
  if (select.dataset.updated !== String(standings.updatedAt)) {
    fillOptions(select, standings.rounds.map(item => [item.id, item.id]), option?.id);
    select.dataset.updated = String(standings.updatedAt);
  }
  set("stats-time", standings.updatedAt ? date.format(new Date(standings.updatedAt)) : null);
  if (standings.updatedAt) element("stats-time").dateTime = standings.updatedAt;
  set("stats-status", standings.error ? (standings.updatedAt ?
    "Источник недоступен. Показаны последние полученные данные." : "Рейтинг пока недоступен. Повторю запрос автоматически.")
    : option ? "" : "Нет результатов по раундам.");
  element("stats-status").hidden = !element("stats-status").textContent;
  const teams = option?.teams ?? [];
  const ownIndex = teams.findIndex(team => team.name.trim().toLocaleLowerCase("ru") === "щибальки");
  const own = teams[ownIndex];
  set("standings-round-label", option?.id);
  set("summary-rank", own ? formatNumber(ownIndex + 1) + " из " + formatNumber(teams.length) : null);
  set("summary-points", formatNumber(own?.points));
  set("summary-score", formatNumber(own?.score));
  set("summary-stats-status", standings.error ? (standings.updatedAt ?
    "Последние полученные данные" : "Рейтинг недоступен") : !option ? "Нет данных по раундам" :
    !own ? "Команды нет в этом раунде" : "");
  const table = element("standings-rows");
  const version = [standings.updatedAt, option?.id].join("|");
  if (table.dataset.version === version) return;
  table.dataset.version = version;
  const rows = teams.map((team, index) => {
    const row = document.createElement("tr");
    if (index === ownIndex) row.classList.add("own");
    for (const value of [index + 1, team.name, team.points, team.score]) {
      const cell = document.createElement("td");
      cell.textContent = formatNumber(value);
      row.append(cell);
    }
    return row;
  });
  table.replaceChildren(...rows);
}

async function tickStats() {
  try {
    standings = await get("/api/stats");
  } catch (error) {
    standings = {...(standings ?? {rounds: [], updatedAt: null}), error: error.message};
  }
  renderStats();
  setTimeout(tickStats, 30000);
}

function zoom(factor, x = view.width / 2, y = view.height / 2) {
  const before = view.scale;
  const scale = Math.max(.15, Math.min(80, (cameraMotion?.target.scale ?? before) * factor));
  const correction = 1 / before - 1 / scale;
  camera("free");
  moveCamera({x: view.x + (x - view.width / 2) * correction,
    y: view.y + (y - view.height / 2) * correction, scale}, 155);
}

let drag;
canvas.addEventListener("pointerdown", event => {
  if (event.button !== 0) return;
  drag = {id: event.pointerId, x: event.clientX, y: event.clientY, moved: false};
  canvas.setPointerCapture(event.pointerId);
});
canvas.addEventListener("pointermove", event => {
  if (!drag || drag.id !== event.pointerId) {
    if (event.pointerType !== "touch") showMapItem(event);
    return;
  }
  element("map-item").hidden = true;
  const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
  if (!drag.moved && Math.hypot(dx, dy) < 4) return;
  cameraMotion = undefined;
  view.x -= dx / view.scale;
  view.y -= dy / view.scale;
  if (view.mode !== "free") camera("free");
  drag = {id: event.pointerId, x: event.clientX, y: event.clientY, moved: true};
  requestDraw();
});
canvas.addEventListener("pointerleave", () => { element("map-item").hidden = true; });
canvas.addEventListener("pointerup", event => {
  if (drag?.id === event.pointerId && !drag.moved) {
    const box = canvas.getBoundingClientRect();
    const hit = frame?.mice.find(member => {
      if (!member.position) return false;
      const [x, y] = project(sampleMouse(member).position);
      return Math.hypot(x - (event.clientX - box.left), y - (event.clientY - box.top)) <=
        Math.max(8, Math.min(22, view.scale * .53));
    });
    if (hit) selectMouse(hit.id);
    else if (layers.deaths && frame?.atlas) {
      const death = frame.atlas.deaths.find(p => {
        const [x,y] = project(p);
        return Math.hypot(x-event.clientX+box.left,y-event.clientY+box.top) <= 7;
      });
      if (death) {
        const [x,y,turn,id] = death;
        const recorded = frame.events.find(e => e.kind === "death" && e.turn === turn && e.mouse === id);
        goToEvent(recorded ?? {position:[x,y],turn});
      }
    }
  }
});
canvas.addEventListener("lostpointercapture", () => { drag = undefined; });
canvas.addEventListener("wheel", event => {
  event.preventDefault();
  const box = canvas.getBoundingClientRect();
  const multiplier = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? view.height : 1;
  const delta = Math.max(-160, Math.min(160, event.deltaY * multiplier));
  if (delta) zoom(Math.exp(-delta * .0018), event.clientX - box.left, event.clientY - box.top);
}, {passive: false});
canvas.addEventListener("keydown", event => {
  const directions = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
  if (!Object.hasOwn(directions, event.key)) return;
  event.preventDefault();
  const [x, y] = directions[event.key];
  const target = cameraMotion?.target ?? view;
  camera("free");
  moveCamera({x: target.x + x * 32 / view.scale, y: target.y + y * 32 / view.scale,
    scale: target.scale}, 135);
});

element("zoom-in").onclick = () => zoom(1.4);
element("zoom-out").onclick = () => zoom(1 / 1.4);
element("arena-fit").onclick = () => {
  cameraMotion = undefined;
  camera("arena");
  draw();
};
element("best-jump").onclick = () => {
  const point = frame?.atlas?.best?.[2];
  if (!point) return;
  camera("free");
  moveCamera({x:point[0], y:point[1], scale:18});
};
element("expand-map").onclick = () => {
  const expanded = canvas.parentElement.classList.toggle("expanded");
  element("expand-map").setAttribute("aria-pressed", String(expanded));
  set("expand-map", expanded ? "Свернуть" : "Развернуть");
  cameraMotion = undefined;
  if (expanded) element("arena-fit").click();
};
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && canvas.parentElement.classList.contains("expanded")) element("expand-map").click();
});
element("fit").onclick = () => {
  camera("overview");
  moveCamera(overviewTarget ??= overviewView(), 225);
};
element("follow").onclick = () => {
  if (view.mode === "follow") {
    cameraMotion = undefined;
    camera("free");
    draw();
    return;
  }
  camera("follow");
  const target = frame?.roster.find(item => item.id === mouse)?.position ?? frame?.mice[0]?.position;
  if (target) moveCamera({x: target[0], y: target[1], scale: followScale}, 220);
  else draw();
};
minimap.onclick = event => {
  if (!miniProjection) return;
  const {x0, y0, scale} = miniProjection;
  camera("free");
  moveCamera({x: (event.offsetX - x0) / scale, y: (event.offsetY - y0) / scale, scale: view.scale});
};
for (const button of document.querySelectorAll("[data-layer]")) {
  button.onclick = () => {
    const layer = button.dataset.layer;
    layers[layer] = !layers[layer];
    button.setAttribute("aria-pressed", String(layers[layer]));
    element("map-item").hidden = true;
    draw();
  };
}
for (const button of document.querySelectorAll("[data-events]")) {
  button.onclick = () => {
    eventFilter = button.dataset.events;
    for (const option of element("event-filters").querySelectorAll("button")) {
      option.setAttribute("aria-pressed", String(option === button));
    }
    element("events").scrollTop = 0;
    renderEvents();
  };
}
element("live").onclick = () => setMode("live");
element("replay").onclick = () => setMode("replay");
element("recording").onchange = event => {
  stopPlayback();
  replayRecording = event.target.value;
  updateTransport();
  loadFrame(replayRecording, 0);
};
element("seek").oninput = event => {
  stopPlayback();
  loadFrame(replayRecording, Number(event.target.value));
};
element("previous").onclick = () => {
  if (!frame || !replayRecording) return;
  stopPlayback();
  loadFrame(replayRecording, frame.index - 1, true);
};
element("next").onclick = () => {
  if (!frame || !replayRecording) return;
  stopPlayback();
  loadFrame(replayRecording, frame.index + 1, true);
};
element("play").onclick = async () => {
  if (playTimer) {
    stopPlayback();
    return;
  }
  if (!frame || !replayRecording) return;
  set("play", "Ⅱ");
  element("play").setAttribute("aria-label", "Пауза");
  element("play").setAttribute("aria-pressed", "true");
  schedulePlayback();
  if (frame.index === frame.count - 1) await loadFrame(replayRecording, 0);
};
element("stats-round").onchange = renderStats;
element("summary-mouse").onchange = event => selectMouse(event.target.value);

reducedMotion.addEventListener("change", () => {
  if (!reducedMotion.matches) return;
  movement.clear();
  if (cameraMotion) Object.assign(view, cameraMotion.target);
  cameraMotion = undefined;
  requestDraw();
});

new ResizeObserver(([entry]) => {
  view.width = entry.contentRect.width;
  view.height = entry.contentRect.height;
  overviewTarget = undefined;
  if (view.mode === "overview") cameraMotion = undefined;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(view.width * ratio);
  canvas.height = Math.round(view.height * ratio);
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  draw();
}).observe(canvas);
updateTransport();
tickLive();
setInterval(tickLive, 1500);
tickStats();


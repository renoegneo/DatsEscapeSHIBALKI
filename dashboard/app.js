const element = id => document.getElementById(id);
const set = (id, text) => {
  const item = element(id);
  const value = String(text ?? "—");
  if (item.textContent !== value) item.textContent = value;
};
const number = Intl.NumberFormat("ru");
const date = Intl.DateTimeFormat("ru", {dateStyle: "short", timeStyle: "medium"});
const position = point => point ? point.join(" / ") : "—";
const canvas = element("map");
const ctx = canvas.getContext("2d");
const art = createArenaArt(ctx, () => draw());
const followScale = 38;
const minimap = element("minimap");
const overview = minimap.getContext("2d");
const layers = {fog: true, grid: true, route: true, traps: true, loot: true, labels: true};

let mode = "live";
let frame;
let mouse;
let replayRecording;
let playTimer;
let requestVersion = 0;
let livePending = false;
let standings;
const names = new Map();
const view = {width: 0, height: 0, x: 0, y: 0, scale: followScale, mode: "follow"};
let miniProjection;
let wallCells = new Set();
let mapItems = new Map();
const svgNamespace = "http://www.w3.org/2000/svg";
const lootTypes = {coins: ["coin", "Монета"], cheese: ["cheese", "Сыр"], bags: ["bag", "Мешок"]};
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

function fit() {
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
  view.x = (minX + maxX) / 2;
  view.y = (minY + maxY) / 2;
  view.scale = Math.max(0.15, Math.min(27, (view.width - 46) / (maxX - minX + 2),
    (view.height - 46) / (maxY - minY + 2)));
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

function draw() {
  const selected = frame?.mice.find(item => item.id === mouse);
  if (view.mode === "overview") fit();
  if (view.mode === "follow") {
    const target = selected?.position ?? frame?.roster.find(item => item.id === mouse)?.position
      ?? frame?.mice[0]?.position;
    if (target) [view.x, view.y] = target;
    else fit();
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
  if (layers.grid) ctx.stroke();
  set("coordinates", frame ? position([Math.round(view.x), Math.round(view.y)]) : "X / Y");
  if (!frame) return;
  const visible = new Set(frame.visible.map(point => point.join(",")));
  const size = scale > 5 ? scale - (layers.grid ? .8 : 0) : Math.max(1, scale);
  const walls = [];
  for (const [x, y, kind] of frame.terrain) {
    const [px, py] = project([x, y]);
    if (px < -scale || py < -scale || px > width + scale || py > height + scale) continue;
    const active = !layers.fog || visible.has([x, y].join(","));
    const left = px - size / 2, top = py - size / 2;
    if (kind === "wall") {
      walls.push([left, top, active, !wallCells.has([x + 1, y].join(",")), !wallCells.has([x, y + 1].join(","))]);
    } else art.tile(left, top, size, scale, false, active);
  }
  for (const [left, top, active, edgeRight, edgeBelow] of walls) {
    art.tile(left, top, size, scale, true, active, edgeRight, edgeBelow);
  }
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
    ctx.moveTo(...project(selected.position));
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
    if (enemy.position) art.mouse(enemy, ...project(enemy.position), scale, "enemy", false);
  }
  for (const member of frame.mice) {
    if (!member.position) continue;
    const [x, y] = project(member.position);
    art.mouse(member, x, y, scale, "own", member.id === mouse);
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
  drawMinimap();
}

function drawMinimap() {
  const width = minimap.clientWidth, height = minimap.clientHeight;
  const ratio = window.devicePixelRatio || 1;
  if (minimap.width !== Math.round(width * ratio) || minimap.height !== Math.round(height * ratio)) {
    minimap.width = Math.round(width * ratio);
    minimap.height = Math.round(height * ratio);
  }
  overview.setTransform(ratio, 0, 0, ratio, 0, 0);
  overview.clearRect(0, 0, width, height);
  if (!frame?.terrain.length) return;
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
    overview.fillStyle = kind === "wall" ? "#3c5571" : "#263b50";
    overview.fillRect(x0 + x * scale, y0 + y * scale, Math.max(1, scale), Math.max(1, scale));
  }
  const boundsWidth = Math.max(4, view.width * scale / view.scale);
  const boundsHeight = Math.max(4, view.height * scale / view.scale);
  overview.strokeStyle = "#a5d5ff";
  overview.strokeRect(x0 + view.x * scale - boundsWidth / 2, y0 + view.y * scale - boundsHeight / 2,
    boundsWidth, boundsHeight);
}

function camera(mode) {
  view.mode = mode;
  element("follow").setAttribute("aria-pressed", String(mode === "follow"));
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

function renderMouse() {
  const list = element("mice");
  const ids = new Set([
    ...(frame?.mice.map(item => item.id) ?? []),
    ...(frame?.roster.map(item => item.id) ?? []),
    ...Object.keys(frame?.orders ?? {}),
  ]);
  if (!ids.has(mouse)) mouse = ids.values().next().value;
  const liveMice = frame?.mice ?? [];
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
      : member ? "Последний кадр · ход " + member.seenTurn : "Команда в журнале";
    const chips = document.createElement("span");
    chips.className = "mouse-chips";
    if (member) {
      chips.append(statChip("coin", "Монеты", cargoValue(member, "coins"), "gold"),
        statChip("cheese", "Сыр", cargoValue(member, "cheese"), "gold"));
      if (member.dashCooldown != null) {
        chips.append(statChip("dash", member.dashCooldown === 0 ? "Рывок готов" : "Ходов до рывка",
          member.dashCooldown === 0 ? "✓" : member.dashCooldown, member.dashCooldown === 0 ? "ready" : ""));
      }
      if (member.speed != null) chips.append(statChip("speed", "Скорость, клеток за ход", member.speed));
    }
    button.append(label, hint, health, detail, chips);
    button.addEventListener("click", () => {
      mouse = id;
      renderMouse();
      draw();
    });
    buttons.push(button);
  }
  list.replaceChildren(...buttons);
  if (focused) buttons.find(button => button.dataset.mouse === focused)?.focus({preventScroll: true});
  const member = liveMice.find(item => item.id === mouse);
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
  set("outcome", result ? [
    result.completed ? "Выполнено" : "Не завершено",
    result.steps == null ? "" : result.steps + " / " + (result.requested ?? order?.path?.length ?? "—") + " шаг.",
  ].filter(Boolean).join(" · ") : order ? "Нет результата в журнале" : null);
  set("reason", result?.reason);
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
  hatch: "Люк", teleport: "Телепорт", ball: "Шар",
};

function renderActivity(data) {
  set("event-count", data.events.length === 45 ? "45 последних" : data.events.length);
  set("enemy-count", data.enemy.length + " видно");
  listDetails("events", data.events.map(event => {
    const wrapper = document.createElement("span");
    const turn = document.createElement("strong");
    turn.className = "event-turn";
    turn.textContent = event.turn;
    if (event.kind === "trap") wrapper.className = "trap-event";
    wrapper.append(turn, [eventNames[event.type] ?? event.type,
      names.get(event.mouse) ?? event.mouse?.slice(0, 8),
      event.position && position(event.position)].filter(Boolean).join(" · "));
    return wrapper;
  }), "Событий за просмотренные ходы нет");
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
  return items;
}

function showMapItem(event) {
  const tip = element("map-item");
  const box = canvas.getBoundingClientRect();
  const x = event.clientX - box.left, y = event.clientY - box.top;
  const gridX = Math.round(view.x + (x - view.width / 2) / view.scale);
  const gridY = Math.round(view.y + (y - view.height / 2) / view.scale);
  const key = [gridX, gridY].join(",");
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

function display(data) {
  if (frame?.recording !== data.recording || frame?.round !== data.round) {
    view.scale = followScale;
    names.clear();
    camera("follow");
  }
  frame = data;
  mapItems = indexMapItems(data);
  element("map-item").hidden = true;
  wallCells = new Set(data.terrain.filter(([, , kind]) => kind === "wall")
    .map(([x, y]) => [x, y].join(",")));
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
  renderActivity(data);
  draw();
  renderStats();
}

async function loadFrame(recording, index) {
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
        JSON.stringify(frame.results) !== JSON.stringify(data.results)) display(data);
    else set("map-status", "Последний доступный кадр · автообновление");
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
  const version = ++requestVersion;
  mode = next;
  element("live").setAttribute("aria-pressed", String(next === "live"));
  element("replay").setAttribute("aria-pressed", String(next === "replay"));
  element("replay-controls").hidden = next !== "replay";
  updateTransport();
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
    await loadFrame(replayRecording, frame.index + 1);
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
  const table = element("standings-rows");
  const version = [standings.updatedAt, option?.id].join("|");
  if (table.dataset.version === version) return;
  table.dataset.version = version;
  const rows = (option?.teams ?? []).map((team, index) => {
    const row = document.createElement("tr");
    if (team.name.trim().toLocaleLowerCase("ru") === "щибальки") row.classList.add("own");
    for (const value of [index + 1, team.name, team.points, team.score]) {
      const cell = document.createElement("td");
      cell.textContent = typeof value === "number" ? number.format(value) : value ?? "—";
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
  view.scale = Math.max(0.15, Math.min(80, before * factor));
  view.x += (x - view.width / 2) * (1 / before - 1 / view.scale);
  view.y += (y - view.height / 2) * (1 / before - 1 / view.scale);
  camera("free");
  draw();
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
  view.x -= dx / view.scale;
  view.y -= dy / view.scale;
  camera("free");
  drag = {id: event.pointerId, x: event.clientX, y: event.clientY, moved: true};
  draw();
});
canvas.addEventListener("pointerleave", () => { element("map-item").hidden = true; });
canvas.addEventListener("pointerup", event => {
  if (drag?.id === event.pointerId && !drag.moved) {
    const box = canvas.getBoundingClientRect();
    const hit = frame?.mice.find(member => member.position && Math.hypot(
      project(member.position)[0] - (event.clientX - box.left),
      project(member.position)[1] - (event.clientY - box.top),
    ) <= Math.max(8, Math.min(22, view.scale * .53)));
    if (hit) {
      mouse = hit.id;
      renderMouse();
      draw();
    }
  }
});
canvas.addEventListener("lostpointercapture", () => { drag = undefined; });
canvas.addEventListener("wheel", event => {
  event.preventDefault();
  const box = canvas.getBoundingClientRect();
  zoom(event.deltaY < 0 ? 1.18 : 1 / 1.18, event.clientX - box.left, event.clientY - box.top);
}, {passive: false});
canvas.addEventListener("keydown", event => {
  const directions = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
  if (!Object.hasOwn(directions, event.key)) return;
  event.preventDefault();
  const [x, y] = directions[event.key];
  view.x += x * 32 / view.scale;
  view.y += y * 32 / view.scale;
  camera("free");
  draw();
});

element("zoom-in").onclick = () => zoom(1.4);
element("zoom-out").onclick = () => zoom(1 / 1.4);
element("fit").onclick = () => { camera("overview"); draw(); };
element("follow").onclick = () => {
  if (view.mode !== "follow") view.scale = followScale;
  camera(view.mode === "follow" ? "free" : "follow");
  draw();
};
minimap.onclick = event => {
  if (!miniProjection) return;
  const {x0, y0, scale} = miniProjection;
  view.x = (event.offsetX - x0) / scale;
  view.y = (event.offsetY - y0) / scale;
  camera("free");
  draw();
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
  loadFrame(replayRecording, frame.index - 1);
};
element("next").onclick = () => {
  if (!frame || !replayRecording) return;
  stopPlayback();
  loadFrame(replayRecording, frame.index + 1);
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

new ResizeObserver(([entry]) => {
  view.width = entry.contentRect.width;
  view.height = entry.contentRect.height;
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


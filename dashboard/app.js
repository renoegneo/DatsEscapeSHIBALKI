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

let mode = "live";
let frame;
let mouse;
let replayRecording;
let playTimer;
let requestVersion = 0;
let livePending = false;
let standings;
const names = new Map();
const view = {width: 0, height: 0, x: 0, y: 0, scale: 1, manual: false};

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
  if (!view.manual) fit();
  const {width, height, scale} = view;
  ctx.clearRect(0, 0, width, height);
  const [originX, originY] = project([0, 0]);
  const grid = scale * Math.max(1, Math.ceil(24 / scale));
  ctx.beginPath();
  ctx.strokeStyle = "#202b2e";
  ctx.lineWidth = 1;
  for (let x = (originX % grid + grid) % grid; x < width; x += grid) {
    ctx.moveTo(x, 0);
    ctx.lineTo(x, height);
  }
  for (let y = (originY % grid + grid) % grid; y < height; y += grid) {
    ctx.moveTo(0, y);
    ctx.lineTo(width, y);
  }
  ctx.stroke();
  set("coordinates", frame ? position([Math.round(view.x), Math.round(view.y)]) : "X / Y");
  if (!frame) return;
  const visible = new Set(frame.visible.map(point => point.join(",")));
  const size = scale > 5 ? scale - 0.65 : Math.max(1, scale);
  for (const [x, y, kind] of frame.terrain) {
    const [px, py] = project([x, y]);
    if (px < -scale || py < -scale || px > width + scale || py > height + scale) continue;
    const active = visible.has([x, y].join(","));
    ctx.fillStyle = kind === "wall" ? (active ? "#6b777d" : "#4c5a60") : (active ? "#384b50" : "#253438");
    ctx.fillRect(px - size / 2, py - size / 2, size, size);
  }
  for (const trap of frame.traps) {
    if (!trap.position) continue;
    const [x, y] = project(trap.position);
    const r = Math.max(4, Math.min(scale * 0.42, 8));
    ctx.beginPath();
    ctx.moveTo(x, y - r);
    ctx.lineTo(x + r, y);
    ctx.lineTo(x, y + r);
    ctx.lineTo(x - r, y);
    ctx.closePath();
    ctx.fillStyle = trap.lastTriggeredTurn != null || trap.active === false ? "#8d6c94" : "#e393e7";
    ctx.fill();
  }
  const selected = frame.mice.find(item => item.id === mouse);
  const path = frame.orders[mouse]?.path ?? [];
  if (selected?.position && path.length) {
    ctx.beginPath();
    ctx.moveTo(...project(selected.position));
    for (const point of path) ctx.lineTo(...project(point));
    ctx.strokeStyle = "#f5ab71";
    ctx.lineWidth = 2.5;
    ctx.setLineDash([4, 3]);
    ctx.stroke();
    ctx.setLineDash([]);
    dot(path.at(-1), 3, "#f5ab71");
  }
  for (const enemy of frame.enemy) dot(enemy.position, 4, "#ff788c");
  for (const member of frame.mice) {
    dot(member.position, member.id === mouse ? 5 : 3.5, member.hp <= 0 ? "#87969a" : "#7de2c4");
  }
  if (selected) dot(selected.position, 8, "#7de2c4", true);
  dot(frame.results[mouse]?.position, 11, "#ffec91", true);
}

function renderMouse() {
  const list = element("mice");
  const ids = new Set([
    ...(frame?.mice.map(item => item.id) ?? []),
    ...Object.keys(frame?.orders ?? {}),
  ]);
  if (!ids.has(mouse)) mouse = ids.values().next().value;
  const liveMice = frame?.mice ?? [];
  set("mouse-count", frame ? "На карте " + liveMice.length : "Нет данных");
  const focused = list.contains(document.activeElement) ? document.activeElement.dataset.mouse : null;
  const buttons = [];
  for (const id of ids) {
    if (!names.has(id)) names.set(id, "Мышь " + (names.size + 1));
    const member = liveMice.find(item => item.id === id);
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.mouse = id;
    button.title = id;
    button.setAttribute("aria-pressed", String(mouse === id));
    const label = document.createElement("span");
    label.textContent = names.get(id);
    const hint = document.createElement("small");
    hint.textContent = member?.hp == null ? id.slice(0, 8) : member.hp + " HP";
    button.append(label, hint);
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
  set("cheese", member?.pocket?.cheese);
  set("coins", member?.pocket?.coins);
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

function display(data) {
  if (frame?.recording !== data.recording || frame?.round !== data.round) view.manual = false;
  frame = data;
  set("round", data.round);
  set("turn", data.turn);
  set("explored", number.format(data.terrain.length));
  set("map-time", date.format(new Date(data.updatedAt)));
  element("map-time").title = "Время изменения raw.jsonl.gz";
  set("map-status", mode === "live" ? "Последний доступный кадр · автообновление" : data.recording);
  element("map-empty").hidden = true;
  element("seek").max = data.count - 1;
  element("seek").value = data.index;
  element("previous").disabled = data.index === 0;
  element("next").disabled = data.index === data.count - 1;
  set("frame-counter", (data.index + 1) + " / " + data.count);
  renderMouse();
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
  set("play", "Играть");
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
  }, 450);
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
  view.manual = true;
  draw();
}

let drag;
canvas.addEventListener("pointerdown", event => {
  if (event.button !== 0) return;
  drag = {id: event.pointerId, x: event.clientX, y: event.clientY, moved: false};
  canvas.setPointerCapture(event.pointerId);
});
canvas.addEventListener("pointermove", event => {
  if (!drag || drag.id !== event.pointerId) return;
  const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
  if (!drag.moved && Math.hypot(dx, dy) < 4) return;
  view.x -= dx / view.scale;
  view.y -= dy / view.scale;
  view.manual = true;
  drag = {id: event.pointerId, x: event.clientX, y: event.clientY, moved: true};
  draw();
});
canvas.addEventListener("pointerup", event => {
  if (drag?.id === event.pointerId && !drag.moved) {
    const box = canvas.getBoundingClientRect();
    const hit = frame?.mice.find(member => member.position && Math.hypot(
      project(member.position)[0] - (event.clientX - box.left),
      project(member.position)[1] - (event.clientY - box.top),
    ) <= 8);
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
  view.manual = true;
  draw();
});

element("zoom-in").onclick = () => zoom(1.4);
element("zoom-out").onclick = () => zoom(1 / 1.4);
element("fit").onclick = () => { view.manual = false; draw(); };
element("live").onclick = () => setMode("live");
element("replay").onclick = () => setMode("replay");
element("recording").onchange = event => {
  stopPlayback();
  replayRecording = event.target.value;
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
  set("play", "Пауза");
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
tickLive();
setInterval(tickLive, 1500);
tickStats();


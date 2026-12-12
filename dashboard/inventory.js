/* Selected mouse inventory, refreshed by the dashboard's normal render cycle. */
const inventoryPanel = document.createElement("section");
inventoryPanel.id = "mouse-inventory";
inventoryPanel.setAttribute("aria-label", "Инвентарь выбранной мыши");
document.querySelector(".activity").prepend(inventoryPanel);

const inventoryStyle = document.createElement("style");
inventoryStyle.textContent = `
#mouse-inventory{background:linear-gradient(135deg,#172936,#121c29)}
#mouse-inventory h2{margin-bottom:5px}
.inventory-caption{font-size:11px;color:#9aadc4;margin:4px 0 10px}
.inventory-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}
.inventory-slot{padding:8px;border:1px solid #30475a;border-radius:6px;background:#172332;min-width:0}
.inventory-slot[data-state="equipped"]{border-color:#367d72;background:#173530}
.inventory-slot[data-state="ready"]{border-color:#746136}
.inventory-slot svg{width:21px;height:21px;display:block;margin-bottom:5px;color:#84c8ed}
.inventory-slot strong{display:block;font-size:12px}
.inventory-slot small{display:block;font-size:10px;color:#a7bbcc;margin-top:4px;line-height:1.4}
.inventory-slot span{display:block;color:#81e2c1;font:600 12px Consolas,monospace;margin-top:4px}
.inventory-slot[data-state="empty"] span{color:#a7bbcc}
`;
document.head.append(inventoryStyle);

const inventoryGlyphs = {
  armor: "M5 3h14v8c0 5-7 10-7 10S5 16 5 11Z",
  cap: "M3 14h18M5 14V11a7 7 0 0 1 14 0v3M12 4v9M3 14v3h18v-3",
  boots: "M7 3h7v10l6 3v5H4v-6h3Z",
  belt: "M2 9h20v7H2ZM9 7h6v11H9Z",
  cheese: "M3 10 15 3l6 6v11H3ZM3 10h18M8 14h1m5 3h2m-1-10h1",
  coins: "M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0ZM12 7v10m-3-8h6m-6 6h6",
  dash: "M14 2 5 14h6l-1 8 9-12h-6Z",
  immunity: "M12 3 3 7v6c0 5 9 9 9 9s9-4 9-9V7ZM8 12l3 3 5-6",
};

function inventorySlot(kind, title, value, detail, state) {
  const slot = document.createElement("div");
  slot.className = "inventory-slot";
  slot.dataset.state = state;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", inventoryGlyphs[kind]);
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "1.6");
  path.setAttribute("stroke-linejoin", "round");
  svg.append(path);
  const label = document.createElement("strong");
  label.textContent = title;
  const amount = document.createElement("span");
  amount.textContent = value;
  const description = document.createElement("small");
  description.textContent = detail;
  slot.append(svg, label, amount, description);
  return slot;
}

function renderInventory() {
  const current = frame?.mice.find(member => member.id === mouse && member.hp > 0);
  const member = current ?? frame?.roster.find(member => member.id === mouse);
  const heading = document.createElement("h2");
  heading.textContent = "Инвентарь";
  const caption = document.createElement("p");
  caption.className = "inventory-caption";
  caption.textContent = member
    ? (names.get(member.id) ?? "Мышь") + (current ? " · ход " + frame.turn : " · последний кадр " + member.seenTurn)
    : "Выберите мышь на карте или в отряде";
  inventoryPanel.replaceChildren(heading, caption);
  if (!member) return;
  const grid = document.createElement("div");
  grid.className = "inventory-grid";
  const equipment = member.equipment;
  const definitions = [
    ["armor", "Броня", "Поглощает один удар мыши"],
    ["cap", "Кепка", "Поглощает урон от ловушки один раз"],
    ["boots", "Сапоги", "+2 к движению и рывку"],
    ["belt", "Пояс", "+2 места для монет и сыра"],
  ];
  for (const [kind, label, detail] of definitions) {
    const value = equipment?.[kind];
    const present = typeof value === "number" || typeof value === "boolean";
    grid.append(inventorySlot(kind, label, present ? value ? "Надето" : "Пустой слот" : "Нет данных",
      detail, present && value ? "equipped" : "empty"));
  }
  grid.append(inventorySlot("coins", "Монеты", cargoValue(member, "coins"), "Груз для сдачи на выходе", "ready"));
  const cheese = member.pocket?.cheese;
  grid.append(inventorySlot("cheese", "Сыр", cargoValue(member, "cheese"),
    cheese > 0 ? "Доступен для лечения и усиления рывка" : "Лечение требует сыра", cheese > 0 ? "ready" : "empty"));
  const cooldown = member.dashCooldown;
  grid.append(inventorySlot("dash", "Рывок",
    cooldown == null ? "Нет данных" : cooldown > 0 ? cooldown + " ход." : "Готов",
    cooldown > 0 ? "До восстановления по данным сервера" : "Для атаки нужна видимая цель",
    cooldown === 0 ? "equipped" : "empty"));
  const immunity = member.immunityTurns;
  grid.append(inventorySlot("immunity", "Иммунитет",
    immunity == null ? "Нет данных" : immunity > 0 ? immunity + " ход." : "Завершён",
    "Защита от атак соперников", immunity > 0 ? "equipped" : "empty"));
  inventoryPanel.append(grid);
}

const renderMouseWithInventory = renderMouse;
renderMouse = function () {
  renderMouseWithInventory();
  renderInventory();
};
renderInventory();

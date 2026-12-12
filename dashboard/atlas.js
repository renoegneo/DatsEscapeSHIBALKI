// Full arena projection. No game API access, only the selected recording.
const trailColors = ["#65e5dc", "#ffba74", "#a898ff", "#80b7ff", "#f489b7", "#c2e984", "#f7d465"];
const atlasCenter = () => frame?.atlas?.size?.map(n => Math.floor(n / 2));
const atlasDistance = (p, c) => Math.hypot(p[0]-c[0], p[1]-c[1]);
const compactMap = () => view.scale < 6;

function arenaView() {
  const center = atlasCenter();
  if (!center) return overviewView();
  const [w, h] = frame.atlas.size;
  const head = document.querySelector(".map-top").offsetHeight + 24;
  const foot = document.querySelector(".map-bottom").offsetHeight + 18;
  const scale = Math.max(.1, Math.min((view.width-24)/w, (view.height-head-foot)/h));
  return {x: center[0], y: center[1] - (head-foot)/(2*scale), scale};
}

function updateDepth() {
  const center = atlasCenter();
  const panel = element("depth");
  panel.hidden = !center;
  if (!center) return;
  const alive = frame.mice.filter(m => m.position && m.hp > 0);
  const best = frame.atlas.best;
  const pace = frame.atlas.pace;
  const now = alive.length ? Math.min(...alive.map(m => atlasDistance(m.position, center))) : null;
  set("distance-now", now == null ? "—" : Math.round(now));
  set("distance-best", best ? Math.round(best[0]) : "—");
  set("depth-turn", best ? "Ход " + best[1] : "—");
  set("depth-rate", pace == null ? "—" : (pace > 0 ? "+" : "") + pace.toFixed(2));
  set("depth-eta", pace > 0 && now != null ? "≈ " + Math.ceil(now/pace) : "—");
  set("depth-center", center.join(" / "));
  set("depth-turn-live", "Ход " + frame.turn);
  const selected = frame.mice.find(m => m.id === mouse);
  set("distance-selected", selected ? Math.round(atlasDistance(selected.position, center)) : "—");
  element("best-jump").disabled = !best;
  const radius = Math.min(...frame.atlas.size)/2;
  element("depth-fill").style.width = (now == null ? 0 : Math.max(0, 100-100*now/radius)) + "%";
}

function drawRings() {
  const center = atlasCenter();
  if (!center || !layers.rings) return;
  const [x,y] = project(center);
  const radius = Math.min(...frame.atlas.size)/2;
  ctx.save();
  ctx.strokeStyle = "#56637788";
  ctx.setLineDash([5,7]);
  ctx.beginPath(); ctx.arc(x,y,radius*view.scale,0,2*Math.PI); ctx.stroke();
  ctx.setLineDash([]);
  for (let d = 100; d < radius; d += 100) {
    const r = d * view.scale;
    ctx.strokeStyle = "rgba(191,91,161,.32)";
    ctx.beginPath(); ctx.arc(x,y,r,0,Math.PI*2); ctx.stroke();
    if (layers.labels && r >= 24) {
      ctx.textAlign="center"; ctx.font="500 11px 'Segoe UI', sans-serif";
      const label = d + (view.width > 450 ? " до центра" : "");
      ctx.fillStyle="#0a1018"; ctx.fillRect(x-ctx.measureText(label).width/2-4,y-r-8,ctx.measureText(label).width+8,16);
      ctx.fillStyle="#da86ba"; ctx.fillText(label,x,y-r+4);
    }
  }
  ctx.restore();
}

function drawAtlasFloor() {
  if (!frame.atlas) return;
  ctx.save();
  const scale = view.scale;
  const size = Math.max(1.15, scale);
  const paint = (points, floor, wall) => {
    for (const [i,j,kind] of points) {
      const [x,y] = project([i,j]);
      if (x < -size || y < -size || x > view.width+size || y > view.height+size) continue;
      ctx.fillStyle = kind === "wall" ? wall : floor;
      ctx.fillRect(x-size/2,y-size/2,size,size);
    }
  };
  if (layers.fog) paint(frame.atlas.prior, "#204443","#387167");
  if (compactMap()) paint(frame.terrain,"#354963","#647893");
  ctx.restore();
}

function drawAtlasMarks() {
  const a = frame.atlas;
  if (!a) return;
  const scale = view.scale, compact = compactMap();
  const center = atlasCenter();
  ctx.save();
  if (layers.tracks) {
    let i = 0;
    for (const [id, segments] of Object.entries(a.tracks)) {
      ctx.strokeStyle = trailColors[i++ % trailColors.length];
      ctx.globalAlpha = id === mouse ? .94 : compact ? .56 : .36;
      ctx.lineWidth = Math.max(id === mouse ? 1.7 : 1, Math.min(4,scale*.14));
      ctx.beginPath();
      for (const segment of segments) {
        if (segment.length < 2) continue;
        ctx.moveTo(...project(segment[0]));
        for (let j=1;j<segment.length;j++) ctx.lineTo(...project(segment[j]));
      }
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }
  if (layers.traps) {
    for (const [i,j,t,kind] of a.traps) {
      const [x,y] = project([i,j]);
      const side = Math.max(4, Math.min(12,scale*.55));
      if (kind === "teleport" || kind === "hatch") {
        art.trap({type:kind},x,y,Math.max(4,Math.min(15,scale*.35)));
      } else {
        ctx.fillStyle = "#ff507a";
        ctx.fillRect(x-side/2,y-side/2,side,side);
      }
      if (scale >= 17 && layers.labels && t != null && frame.turn-t < 5 && kind !== "trap") {
        ctx.fillStyle="#fff";ctx.font="bold 12px monospace";
        ctx.fillText("~"+(t+5-frame.turn),x+7,y-6);
      }
    }
    for (const ball of frame.traps.filter(t => t.type === "ball" && t.active !== false)) {
      let [dx,dy] = {left:[-1,0],right:[1,0],up:[0,-1],down:[0,1]}[ball.facing] ?? [0,0];
      let [x,y] = ball.position;
      ctx.beginPath();ctx.moveTo(...project([x,y]));
      for (let step=0;step<6;step++) {
        if (wallCells.has([x+dx,y+dy].join(","))) {dx=-dx;dy=-dy;}
        if (wallCells.has([x+dx,y+dy].join(","))) break;
        x+=dx;y+=dy;ctx.lineTo(...project([x,y]));
      }
      ctx.strokeStyle="#ff906c";ctx.lineWidth=2;ctx.setLineDash([4,3]);ctx.stroke();ctx.setLineDash([]);
    }
  }
  if (layers.deaths) for (const [i,j] of a.deaths) {
    const [x,y] = project([i,j]);
    const r = compact ? 4 : 7;
    ctx.beginPath();ctx.moveTo(x-r,y-r);ctx.lineTo(x+r,y+r);ctx.moveTo(x+r,y-r);ctx.lineTo(x-r,y+r);
    ctx.lineWidth=4;ctx.strokeStyle="#08101c";ctx.stroke();
    ctx.lineWidth=1.8;ctx.strokeStyle="#fff5fd";ctx.stroke();
  }
  if (center) {
    const [x,y] = project(center);
    const side = scale*5;
    ctx.fillStyle="#41edaa24";ctx.strokeStyle="#54efba";ctx.lineWidth=1.5;
    ctx.fillRect(x-side/2,y-side/2,side,side);
    ctx.strokeRect(x-side/2,y-side/2,side,side);
    if (side < 22) {
      ctx.lineWidth=2.5;ctx.beginPath();ctx.arc(x,y,10,0,2*Math.PI);ctx.stroke();
    }
    if (layers.labels) {
      ctx.fillStyle="#55eeb8";ctx.font="bold 12px 'Segoe UI', sans-serif";
      ctx.textAlign="left";ctx.fillText("ВЫХОД",x+Math.max(15,side/2+5),y+4);
    }
  }
  ctx.restore();
}

function createArenaArt(ctx, onReady) {
  const sprite = new Image();
  const texture = document.createElement("canvas");
  texture.width = texture.height = 256;
  let spriteReady = false;
  sprite.addEventListener("load", () => {
    const buffer = texture.getContext("2d");
    buffer.imageSmoothingQuality = "high";
    buffer.drawImage(sprite, 0, 0, texture.width, texture.height);
    spriteReady = true;
    onReady();
  }, {once: true});
  sprite.src = "/mouse-overhead.png";
  const angles = {up: 0, right: Math.PI / 2, down: Math.PI, left: -Math.PI / 2};

  function ellipse(x, y, rx, ry, paint) {
    ctx.beginPath();
    ctx.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2);
    ctx.fillStyle = paint;
    ctx.fill();
  }

  function shape(points, paint) {
    ctx.beginPath();
    ctx.moveTo(...points[0]);
    for (const point of points.slice(1)) ctx.lineTo(...point);
    ctx.closePath();
    ctx.fillStyle = paint;
    ctx.fill();
  }

  function tile(x, y, size, cell, wall, lit, edgeRight, edgeBelow) {
    if (cell < 7) {
      ctx.fillStyle = wall ? (lit ? "#687e99" : "#344762") : (lit ? "#2c4057" : "#182638");
      ctx.fillRect(x, y, size, size);
      return;
    }
    const detail = Math.max(1, cell * .037);
    if (!wall) {
      ctx.fillStyle = lit ? "#293b50" : "#152234";
      ctx.fillRect(x, y, size, size);
      ctx.fillStyle = lit ? "#30455d" : "#1a293b";
      ctx.fillRect(x, y, size, detail);
      return;
    }
    const side = Math.min(size * .26, 12);
    const face = Math.min(size * .09, 4);
    const right = x + size, bottom = y + size;
    ctx.fillStyle = lit ? "#536a84" : "#34455b";
    ctx.fillRect(x, y, size, size);
    shape([[x, y], [right, y], [right - face, y + face], [x + face, y + face]], lit ? "#7b91a8" : "#4d5f76");
    shape([[x, y], [x + face, y + face], [x + face, bottom - face], [x, bottom]], lit ? "#627992" : "#40536b");
    shape([[x, bottom], [x + face, bottom - face], [right - face, bottom - face], [right, bottom]], lit ? "#3d5069" : "#26364b");
    if (edgeBelow) {
      shape([[x, bottom], [right, bottom], [right, bottom + side], [x, bottom + side * .8]], lit ? "#253347" : "#172435");
      ctx.fillStyle = "#070c1550";
      ctx.fillRect(x, bottom + side * .8, size, Math.max(1, side * .55));
    }
    if (edgeRight) {
      shape([[right, y], [right + side * .57, y + face], [right + side * .57, bottom - face], [right, bottom]], lit ? "#35465e" : "#202d40");
    }
  }

  function ground(x, y, size) {
    ellipse(x, y + size * .20, size * .82, size * .38, "#050911aa");
  }

  function loot(kind, x, y, size) {
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(size, size);
    ground(0, .46, .8);
    if (kind === "coins") {
      ellipse(0, .25, 1.03, .65, "#8a5925");
      const metal = ctx.createLinearGradient(0, -.65, .54, .48);
      metal.addColorStop(0, "#fff2a6");
      metal.addColorStop(.46, "#fcd365");
      metal.addColorStop(1, "#bd782b");
      ellipse(0, 0, 1.03, .63, metal);
      ctx.beginPath();
      ctx.ellipse(0, 0, .73, .42, 0, 0, Math.PI * 2);
      ctx.strokeStyle = "#ffe6a2";
      ctx.lineWidth = .09;
      ctx.stroke();
      shape([[-.12, -.19], [.26, -.19], [.16, .16], [-.23, .16]], "#bd782b");
    } else if (kind === "cheese") {
      shape([[-1, -.2], [.94, -.48], [.9, .43], [-.7, .71], [-1, .46]], "#ae6022");
      shape([[-1, -.2], [.24, -.9], [.94, -.48], [-.7, .26]], "#ffc65f");
      shape([[-1, -.2], [-.7, .26], [-.7, .71], [-1, .46]], "#ee9f3d");
      ctx.beginPath();
      ctx.moveTo(-.87, -.22);
      ctx.lineTo(.24, -.84);
      ctx.lineTo(.77, -.51);
      ctx.lineWidth = .1;
      ctx.strokeStyle = "#ffeb9b";
      ctx.stroke();
      ellipse(-.29, -.22, .18, .11, "#b27127");
      ellipse(.32, -.48, .15, .10, "#bb7a2a");
      ellipse(.1, .32, .13, .09, "#713b1b");
    } else if (["boots", "armors", "caps", "belts"].includes(kind)) {
      ctx.fillStyle = {boots:"#dcaa73",armors:"#8fb9d4",caps:"#a692ee",belts:"#e9c471"}[kind];
      ctx.strokeStyle = "#e1ecff";
      ctx.lineWidth = .12;
      if (kind === "armors") {
        shape([[0,-1],[.85,-.6],[.7,.5],[0,1],[-.7,.5],[-.85,-.6]],ctx.fillStyle);
      } else if (kind === "boots") {
        shape([[-.7,-1],[.25,-1],[.25,.3],[1,.5],[1,1],[-.7,1]],ctx.fillStyle);
      } else if (kind === "caps") {
        ctx.beginPath();ctx.arc(0,0,.9,Math.PI,0);ctx.fill();
        ctx.fillRect(-.9,0,1.8,.3);ctx.fillRect(.1,.25,1,.25);
      } else {
        ctx.fillRect(-1,-.4,2,.8);ctx.strokeRect(-.3,-.6,.6,1.2);
      }
    } else {
      const cloth = ctx.createLinearGradient(-.7, -.4, .8, .55);
      cloth.addColorStop(0, "#d5a168");
      cloth.addColorStop(.55, "#a16f44");
      cloth.addColorStop(1, "#62422e");
      ctx.beginPath();
      ctx.moveTo(-.38, -.57);
      ctx.bezierCurveTo(-.86, -.29, -1.06, .19, -.78, .68);
      ctx.quadraticCurveTo(0, 1, .76, .68);
      ctx.bezierCurveTo(1.03, .21, .75, -.3, .35, -.57);
      ctx.fillStyle = cloth;
      ctx.fill();
      shape([[-.37, -.54], [-.55, -.96], [.44, -.94], [.35, -.54]], "#ac7b51");
      shape([[-.49, -.59], [.46, -.59], [.43, -.43], [-.46, -.42]], "#ebc281");
    }
    ctx.restore();
  }

  function trap(item, x, y, size) {
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(size, size);
    if (item.type === "ball") {
      ctx.globalAlpha = item.active === false ? .5 : 1;
      ground(0, .56, 1);
      const stone = ctx.createRadialGradient(-.36, -.44, .03, .05, .05, 1.1);
      stone.addColorStop(0, "#e1edf6");
      stone.addColorStop(.43, "#8497ad");
      stone.addColorStop(1, "#283548");
      ellipse(0, 0, 1, 1, stone);
      shape([[-.22, -.8], [.26, -.83], [.13, -.56], [-.32, -.46]], "#e1edf65a");
    } else if (item.type === "hatch") {
      ground(0, .46, 1);
      shape([[-.96, -.68], [.69, -.86], [.99, .62], [-.65, .8]], "#593454");
      shape([[-.95, -.68], [.69, -.86], [.93, .42], [-.69, .61]], "#9c5c8e");
      shape([[-.77, -.57], [.56, -.71], [.72, .29], [-.57, .45]], "#492b46");
      shape([[-.56, -.17], [.61, -.29], [.64, -.13], [-.53, -.01]], "#d08fba");
    } else {
      ellipse(0, 0, 1.17, 1.17, "#472e6860");
      ellipse(0, 0, .91, .91, "#2a1e45");
      ctx.lineWidth = .12;
      ctx.strokeStyle = "#cb9cfd";
      ctx.beginPath();
      ctx.arc(0, 0, 1.06, 0, Math.PI * 2);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(0, 0, .59, -.75, Math.PI * 1.05);
      ctx.arc(.02, -.05, .28, Math.PI * 1.05, Math.PI * 1.8);
      ctx.strokeStyle = "#b878f5";
      ctx.stroke();
    }
    ctx.restore();
  }

  function mouse(item, x, y, cell, team, selected, facing = angles[item.facing] ?? 0) {
    const color = team === "enemy" ? "#ff839e" : "#82c7ff";
    const size = Math.min(102, Math.max(20, cell * 1.86));
    const marker = Math.max(3, Math.min(size * .27, 23));
    const alive = item.hp == null || item.hp > 0;
    ellipse(x, y, marker, marker * .69, alive ? color + "38" : "#66768738");
    if (selected || team === "enemy") {
      ctx.beginPath();
      ctx.ellipse(x, y, marker + 1, marker * .69 + 1, 0, 0, Math.PI * 2);
      ctx.strokeStyle = color;
      ctx.lineWidth = selected ? 1.75 : 1.15;
      ctx.stroke();
    }
    if (cell < 8 || !spriteReady) {
      ellipse(x, y, 3.5, 3.5, alive ? color : "#87969a");
      return;
    }
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(facing);
    ground(0, 0, size * .22);
    if (!alive) ctx.globalAlpha = .42;
    ctx.drawImage(texture, -size * .5, -size * .36, size, size);
    ctx.restore();
  }

  function arrow(x, y, fromX, fromY, size) {
    if (x === fromX && y === fromY) return;
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(Math.atan2(y - fromY, x - fromX));
    shape([[size, 0], [-size * .59, -size * .68], [-size * .25, 0], [-size * .59, size * .68]], "#82c8ff");
    shape([[size, 0], [-size * .25, 0], [-size * .59, size * .68]], "#4388c7");
    ctx.restore();
  }

  return {tile, loot, trap, mouse, arrow};
}


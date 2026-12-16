"use strict";
const $ = (s) => document.querySelector(s);
const canvas = $("canvas"),
  c = canvas.getContext("2d"),
  panel = $("section");
const {
  title,
  rule,
  scene,
  goal,
  controls,
  asset,
  events,
  seconds,
  target,
  wave,
  speed,
  lives,
  color,
} = level;
const jump = rule === "jump",
  hunt = rule === "hunt",
  grab = rule === "catch";
const [sky, horizon, land, light] = [
  ["#7b4eac", "#ffb278", "#3c2859", "#ffdb75"],
  ["#14c9e4", "#12396c", "#0c2843", "#85f8ff"],
  ["#161041", "#873dae", "#301360", "#fab4fa"],
  ["#4cbad8", "#f0e97e", "#217461", "#ffdf42"],
  ["#20134a", "#ff3992", "#211346", "#1ef3ff"],
  ["#192968", "#4de3ca", "#27558a", "#f2fcff"],
][scene];
const accent =
  [
    "#ff6254",
    "#ff9741",
    "#ffe452",
    "#8aff77",
    "#48ffe5",
    "#6498ff",
    "#a373ff",
    "#ff71ac",
  ]["红橙黄绿青蓝紫粉".indexOf(color)] || light;
const sprites = [
  [
    "w.....w....",
    "wwwwwbw...w",
    "wwbwwwk..ww",
    ".wwwww..www",
    "..rrrrrrww.",
    ".wwwwwwww..",
    "..w...w....",
  ],
  [
    "...yy......",
    "...y.......",
    "..yyyyyyy..",
    "y.yywwwyyy.",
    "yyyywbbbyyy",
    "y.yywwwyyy.",
    "..yyyyyyy..",
  ],
  [
    "..wwwww..",
    ".wbbbbbw.",
    ".wbbhbbw.",
    ".wbbbbbw.",
    "..wwwww..",
    "wrwwrwwrw",
    "..wwwww..",
    "..w...w..",
  ],
  [
    "..ww.ww..",
    "..wwwww..",
    ".kykykyy.",
    "kkykykybk",
    ".kykykyy.",
    "..k...k..",
  ],
  [
    "..rrrrr..",
    ".rbbbbbr.",
    "krhhhhhrk",
    "krrrrrrrk",
    ".wrrrrrw.",
    "krrrrrrrk",
    "k..yyy..k",
  ],
  [
    "..kkkkk..",
    ".kwwwwwk.",
    ".kwbw bwk.".replace(" ", ""),
    ".kwwyywwk.",
    "kkwwwwwkk",
    ".kwwwwwk.",
    "..yy.yy..",
  ],
];
const palette = {
  w: "#fff8e7",
  b: "#151934",
  y: "#ffbf23",
  k: "#202035",
  h: "#6ce7fa",
  r: "#ff4b38",
};
let actor,
  video = $("video");
const ready = () => parent.postMessage({ type: "ready" }, "*");
const fail = () => parent.postMessage({ type: "fail" }, "*");
if (asset?.endsWith("mp4")) {
  video.onloadeddata = ready;
  video.onerror = fail;
  video.src = asset;
  video.play().catch(() => {});
} else if (asset) {
  actor = new Image();
  actor.onload = ready;
  actor.onerror = fail;
  actor.src = asset;
} else ready();
let playing = false,
  items,
  x,
  y,
  vy,
  jumps,
  score,
  hp,
  t,
  inv,
  next,
  n,
  last,
  dest;
const keys = new Set();
function reset() {
  items = [];
  x = jump ? 94 : 360;
  y = hunt ? 210 : 329;
  vy = jumps = t = inv = score = n = 0;
  hp = lives;
  next = 0.5;
  dest = null;
  keys.clear();
}
function start() {
  reset();
  playing = true;
  panel.hidden = true;
  last = performance.now();
  window.focus();
}
function end(win) {
  playing = false;
  panel.hidden = false;
  $("h1").textContent = win ? "挑战成功！" : "再试一次";
  $("p").textContent =
    "得分 " +
    (hunt || grab ? score : Math.floor(t)) +
    "  ·  " +
    t.toFixed(1) +
    " 秒";
  $("button").textContent = "重新开始";
}
function leap() {
  if (jumps < 2) {
    vy = -410;
    jumps++;
  }
}
$("button").onclick = start;
window.onkeydown = (e) => {
  if (e.code === "Space" || e.code.startsWith("Arrow")) e.preventDefault();
  if (!playing) {
    if (e.code === "Space" || e.code === "Enter") start();
    return;
  }
  if (!e.repeat && ["Space", "ArrowUp", "KeyW"].includes(e.code)) leap();
  keys.add(e.code);
  dest = null;
};
window.onkeyup = (e) => keys.delete(e.code);
window.onblur = () => keys.clear();
function aim(e) {
  dest = [
    (e.offsetX * 720) / canvas.clientWidth,
    (e.offsetY * 405) / canvas.clientHeight,
  ];
}
canvas.onpointerdown = (e) => {
  canvas.setPointerCapture(e.pointerId);
  if (jump) leap();
  else aim(e);
};
canvas.onpointermove = (e) => {
  if (e.buttons && !jump) aim(e);
};
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
function tick(dt) {
  t += dt;
  inv -= dt;
  if (jump) {
    vy += 1060 * dt;
    y += vy * dt;
    if (y >= 329) {
      y = 329;
      vy = jumps = 0;
    }
  } else {
    const axis = (a, b) => +(keys.has("Arrow" + a) || keys.has("Key" + b));
    x = clamp(
      x +
        dt *
          365 *
          (dest
            ? clamp((dest[0] - x) / 9, -1, 1)
            : axis("Right", "D") - axis("Left", "A")),
      20,
      700,
    );
    if (hunt)
      y = clamp(
        y +
          dt *
            365 *
            (dest
              ? clamp((dest[1] - y) / 9, -1, 1)
              : axis("Down", "S") - axis("Up", "W")),
        54,
        379,
      );
  }
  if (t >= next) {
    const [a, b, d] = events[n++ % events.length];
    const good = grab || (hunt && n % 3 !== 0);
    items.push({
      x: jump ? 755 : 40 + a * 640,
      y: jump ? 331 : hunt ? 70 + b * 280 : -14,
      age: 0,
      v: (145 + 70 * b + (45 * t) / seconds) * speed,
      good,
      phase: d * 6.28,
    });
    next =
      t +
      (jump
        ? (1.6 + d * 0.6) / speed
        : grab
          ? 0.78
          : hunt
            ? 0.63
            : 0.49 / speed);
  }
  items = items.filter((o) => {
    o.age += dt;
    if (jump) o.x -= o.v * 1.42 * dt;
    else if (!hunt) o.y += o.v * dt;
    o.cx = o.x + (wave && !jump ? 32 * Math.sin(o.age * 3 + o.phase) : 0);
    if (Math.hypot(x - o.cx, y - o.y) < 29) {
      if (o.good) score++;
      else if (inv < 0) {
        hp--;
        inv = 1.2;
      }
      return false;
    }
    return o.x > -30 && o.y < 440 && (!hunt || o.age < 4);
  });
  if (hp <= 0) end(false);
  else if (hunt || grab) {
    if (score >= target) end(true);
    else if (t >= seconds) end(false);
  } else if (t >= seconds) end(true);
}
function rect(x, y, w, h, fill) {
  c.fillStyle = fill;
  c.fillRect(Math.floor(x), Math.floor(y), w, h);
}
function draw() {
  const g = c.createLinearGradient(0, 0, 0, 405);
  g.addColorStop(0, sky);
  g.addColorStop(1, horizon);
  rect(0, 0, 720, 405, g);
  if (video.readyState >= 2) c.drawImage(video, 0, 0, 720, 405);
  else {
    c.fillStyle = light;
    c.beginPath();
    c.arc(535, 116, 57, 0, Math.PI * 2);
    c.fill();
    for (let i = 0; i < 95; i++) {
      const sx = (((i * 149 - t * ((i % 5) + 2)) % 720) + 720) % 720,
        sy = (i * i * 173) % 313;
      rect(sx, sy, 2 + (i % 3), 2 + (i % 3), "#ffffff99");
      if (i % 12 === 0) rect(sx - 2, sy + 1, 9, 1, "#fff");
    }
    for (let j = 0; j < 3; j++) {
      c.globalAlpha = 0.25 + j * 0.22;
      for (let i = 0; i < 730; i += 5) {
        const u = i + t * 14 * (j + 1);
        const h =
          scene === 4
            ? Math.sin(Math.floor(u / 44) * 14) * 57
            : 33 * Math.sin(u / 68 + j) + 17 * Math.sin(u / 21);
        rect(i, 229 + j * 61 + h, 6, 222, land);
      }
    }
    c.globalAlpha = 1;
  }
  if (jump) {
    rect(0, 347, 720, 58, land);
    rect(0, 347, 720, 5, light);
    for (let i = 0; i < 16; i++)
      rect(i * 50 - ((t * 250) % 50), 361, 25, 4, sky);
  }
  for (const o of items) {
    c.save();
    c.translate(o.cx, o.y);
    c.rotate(t * 2);
    c.beginPath();
    for (let i = 0; i < 12; i++) {
      const r = i % 2 ? 8 : 16;
      c.lineTo(
        r * Math.cos((i * Math.PI) / 6),
        r * Math.sin((i * Math.PI) / 6),
      );
    }
    c.closePath();
    c.fillStyle = o.good ? "#ffdc42" : "#ff385a";
    c.strokeStyle = o.good ? "#fffcc2" : "#471227";
    c.lineWidth = 3;
    c.fill();
    c.stroke();
    rect(-3, -3, 6, 6, o.good ? "white" : "#421a36");
    c.restore();
  }
  c.save();
  c.translate(x, y);
  c.shadowColor = accent;
  c.shadowBlur = 12;
  if (inv > 0 && Math.floor(inv * 10) % 2) c.globalAlpha = 0.4;
  if (actor?.naturalWidth) c.drawImage(actor, -20, -20, 40, 40);
  else
    sprites[scene].forEach((row, j) =>
      [...row].forEach((p, i) => {
        if (palette[p]) rect(i * 4 - 18, j * 4 - 14, 4, 4, palette[p]);
      }),
    );
  c.restore();
  rect(13, 12, 694, 36, "#120f32b5");
  c.fillStyle = "white";
  c.font = "bold 17px system-ui";
  c.fillText("♥ ".repeat(hp), 27, 36);
  c.fillText(
    hunt || grab ? "★ " + score + " / " + target : "得分  " + Math.floor(t),
    320,
    36,
  );
  c.fillText(Math.ceil(Math.max(0, seconds - t)) + " s", 642, 36);
  rect(13, 48, 694 * Math.max(0, 1 - t / seconds), 3, accent);
}
function frame(now) {
  try {
    if (playing) tick(Math.min(0.034, (now - last) / 1000));
    last = now;
    draw();
    requestAnimationFrame(frame);
  } catch {
    fail();
  }
}
reset();
$("h1").textContent = title;
$("p").textContent = goal;
$("span").textContent = controls;
requestAnimationFrame(frame);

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
  speed: baseSpeed,
  lives,
  color,
} = level;
let speed = baseSpeed;
function currentPhase() {
  const phases = level.phases || [];
  return phases[Math.min(phases.length - 1, Math.floor(t / seconds * phases.length))];
}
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
let backdrop;
const loads = [];
function loadVisual(el,name,movie=false) {
  loads.push(new Promise((resolve,reject) => {
    el[movie ? "onloadeddata" : "onload"] = resolve;
    el.onerror = reject;
    el.src = name;
    if (movie) el.play().catch(()=>{});
  }));
}
if (asset && !asset.endsWith(".mp4")) loadVisual(actor = new Image(),asset);
const background = level.background || (asset?.endsWith(".mp4") ? asset : null);
if (background?.endsWith(".mp4")) loadVisual(video,background,true);
else if (background) loadVisual(backdrop = new Image(),background);
Promise.all(loads).then(ready,fail);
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
const snake = rule === "snake", paddle = rule === "breakout", arena = rule === "arena";
const scored = !jump && rule !== "dodge";
let counts, slow, magnet, particles, trail, bricks, ball, body, food, direction, pending, stepAt;
let paused = false, audio, muted = true;

function tone(freq) {
  if (muted || !audio) return;
  const osc = audio.createOscillator(), gain = audio.createGain();
  osc.type = "triangle";
  osc.frequency.value = freq;
  gain.gain.value = .075;
  gain.gain.exponentialRampToValueAtTime(.001, audio.currentTime + .16);
  osc.connect(gain).connect(audio.destination);
  osc.start();
  osc.stop(audio.currentTime + .16);
}
function sparks(px, py, color) {
  for (let i = 0; i < 12; i++)
    particles.push({x:px, y:py, dx:115*Math.cos(i*2.4), dy:115*Math.sin(i*2.4), life:.46, color});
  particles = particles.slice(-120);
}
function emit(name) {
  counts[name] = (counts[name] || 0) + 1;
  respond(name, counts[name]);
}
function effect(action, value) {
  switch (action) {
    case "shield": inv = Math.max(inv, value); break;
    case "heal": hp = Math.min(lives, hp + value); break;
    case "bonus": score += value; break;
    case "slow": slow = Math.max(slow, value); break;
    case "magnet": magnet = Math.max(magnet, value); break;
    case "burst": items.forEach(o => { if (!o.good) o.dead = true; }); break;
    default:
      for (let i=0; i<value && items.length<70; i++) {
        const [a,b,d] = events[n++ % events.length];
        const good = action === "star";
        const px = good ? 55 + a*610 : (x < 360 ? 665 : 55);
        items.push({x:px, cx:px, y:78+b*280, age:0, good, action, phase:d*6.28, v:100});
      }
  }
}
function reward(px, py) {
  score++;
  emit("collect");
  tone(510 + (score%6)*60);
  sparks(px,py,"#fff488");
}
function damage() {
  if (inv > 0) return;
  hp--;
  inv = 1.2;
  tone(120);
  sparks(x,y,"#ff5971");
  emit("hurt");
}
function serveBall() {
  ball = {x, y:y-31, dx:x>360 ? -160 : 160, dy:-286};
}
function newBoard() {
  counts = {};
  slow = magnet = stepAt = 0;
  particles = [];
  trail = [];
  if (snake) {
    x=360; y=220;
    body = [[x,y],[340,y],[320,y]];
    direction = pending = [1,0];
    food = [460,220];
  }
  if (paddle) {
    y=364;
    serveBall();
    bricks = Array.from({length:40}, (_,i) => ({x:31+66*(i%10), y:72+25*Math.floor(i/10), i}));
  }
}
function steer(dx,dy) {
  if (dx*direction[0]+dy*direction[1] !== -1) pending = [dx,dy];
}
function moveSnake() {
  if (t < stepAt) return;
  stepAt = t + .115 / speed * (slow>0 ? 1.5 : 1);
  direction = pending;
  x = 20 + (x-20 + direction[0]*20 + 700)%700;
  y = 80 + (y-80 + direction[1]*20 + 300)%300;
  if (x === food[0] && y === food[1]) {
    reward(x,y);
    const [a,b] = events[n++ % events.length];
    const cells = [];
    for (let i=20;i<=700;i+=20)
      for (let j=80;j<=360;j+=20)
        if (Math.abs(i-x)+Math.abs(j-y) <= 200 && !body.some(([u,v])=>u===i && v===j) && (i!==x || j!==y))
          cells.push([i,j]);
    food = cells[Math.floor(a*cells.length)] || [20,80+20*Math.floor(b*14)];
  } else body.pop();
  if (body.some(([u,v])=>u===x && v===y)) {
    damage();
    body = body.slice(0,2);
  }
  body.unshift([x,y]);
}
function rebound(dt) {
  const b = ball;
  b.x += b.dx * dt;
  b.y += b.dy * dt;
  if ((b.x < 10 && b.dx < 0) || (b.x > 710 && b.dx > 0)) b.dx *= -1;
  if (b.y < 65 && b.dy < 0) b.dy *= -1;
  if (b.dy>0 && b.y>=y-19 && b.y<y+4 && Math.abs(b.x-x)<79) {
    b.dy = -286;
    b.dx = clamp((b.x-x)*4,-246,246);
    tone(380);
    emit("bounce");
  }
  if (b.y>410) {
    damage();
    serveBall();
    return;
  }
  const i = bricks.findIndex(o=>b.x>=o.x-7 && b.x<=o.x+67 && b.y>=o.y-7 && b.y<=o.y+26);
  if (i>=0) {
    bricks.splice(i,1);
    b.dy *= -1;
    reward(b.x,b.y);
  }
}
function drawBoard() {
  if (paddle) {
    for (const o of bricks) {
      rect(o.x,o.y,60,19,["#ffd354","#ff7b67","#6ee7ee","#928cff"][Math.floor(o.i/10)]);
      rect(o.x,o.y,60,4,"#ffffff80");
      rect(o.x,o.y+15,60,4,"#10173433");
    }
    rect(x-70,y-8,140,17,accent);
    rect(x-70,y-8,140,4,"white");
    c.fillStyle="white";
    c.beginPath(); c.arc(ball.x,ball.y,9,0,Math.PI*2); c.fill();
  }
  if (snake) {
    rect(8,68,704,304,"#130d3444");
    for (const [px,py] of body.slice(1)) {
      rect(px-9,py-9,18,18,accent);
      rect(px-8,py-8,15,4,"#ffffff80");
    }
    rect(food[0]-9,food[1]-9,18,18,"#ffbf2e");
    rect(food[0]-4,food[1]-4,8,8,"white");
  }
  c.save();
  trail.forEach(([px,py],i)=>{c.globalAlpha=.035*i;rect(px-5,py-5,10,10,accent)});
  particles.forEach(o=>{c.globalAlpha=o.life*2; rect(o.x,o.y,5,5,o.color)});
  c.restore();
  if (inv>0) {
    c.beginPath(); c.arc(x,y,28,0,Math.PI*2);
    c.strokeStyle="#a8fcff"; c.lineWidth=3; c.stroke();
  }
}
function pauseGame() {
  if (!playing) return;
  paused = !paused;
  $("#pause").textContent = paused ? "继续" : "暂停";
  keys.clear();
  panel.hidden = !paused;
  $("h1").textContent = title;
  $("p").textContent = goal;
  $("section button").textContent = "继续游戏";
  last = performance.now();
}
$("#pause").onclick = pauseGame;
$("#sound").onclick = () => {
  if (!audio) audio = new AudioContext();
  muted = !muted;
  $("#sound").textContent = muted ? "音效 关" : "音效 开";
  tone(660);
};

const keys = new Set();
function reset() {
  items = [];
  speed = baseSpeed;
  x = jump ? 94 : 360;
  y = hunt ? 210 : 329;
  vy = jumps = t = inv = score = n = 0;
  hp = lives;
  next = 0.5;
  dest = null;
  keys.clear();
  newBoard();
}
function start() {
  if (paused) return pauseGame();
  reset();
  emit("start");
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
    (scored ? score : Math.floor(t)) +
    "  ·  " +
    t.toFixed(1) +
    " 秒";
  $("button").textContent = "重新开始";
}
function leap() {
  if (jumps < 2) {
    vy = -410;
    jumps++;
    emit("jump");
    tone(330);
  }
}
$("button").onclick = start;
window.onkeydown = (e) => {
  if (e.code === "Space" || e.code.startsWith("Arrow")) e.preventDefault();
  if (e.code === "KeyP" || e.code === "Escape") return pauseGame();
  if (paused) return;
  if (!playing) {
    if (e.code === "Space" || e.code === "Enter") start();
    return;
  }
  if (snake) {
    const dirs = {ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0],
      KeyW:[0,-1],KeyS:[0,1],KeyA:[-1,0],KeyD:[1,0]};
    if (dirs[e.code]) steer(...dirs[e.code]);
  }
  if (jump && !e.repeat && ["Space", "ArrowUp", "KeyW"].includes(e.code)) leap();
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
  if (snake) {
    const dx = dest[0]-x, dy = dest[1]-y;
    if (Math.abs(dx)>Math.abs(dy)) steer(Math.sign(dx),0);
    else if (dy) steer(0,Math.sign(dy));
  }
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
  const before = Math.floor(t);
  t += dt;
  speed = baseSpeed * (currentPhase()?.pace ?? 1);
  inv -= dt;
  magnet -= dt;
  slow -= dt;
  if (Math.floor(t) > before) emit("second");
  particles = particles.filter(o => {
    o.x += o.dx*dt;
    o.y += o.dy*dt;
    o.dy += 190*dt;
    return (o.life -= dt) > 0;
  });
  trail.push([x,y]);
  if (trail.length > 10) trail.shift();
  const worldDt = dt * (slow>0 ? .55 : 1);
  if (snake) moveSnake();
  else if (jump) {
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
    if (hunt || arena)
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
  if (paddle) rebound(worldDt * speed);
  if (!arena && !snake && !paddle && t >= next) {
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
    if (o.dead) return false;
    o.age += worldDt;
    if (o.action === "chaser" || (o.good && magnet>0 && !grab)) {
      const theta = Math.atan2(y-o.y,x-o.x);
      const delta = worldDt * (o.good ? 350 : 110*speed);
      o.x += Math.cos(theta)*delta;
      o.y += Math.sin(theta)*delta;
    } else if (o.action === "orbit") {
      o.x = 360 + 254*Math.cos(o.age*speed+o.phase);
      o.y = 220 + 130*Math.sin(o.age*speed+o.phase);
    } else if (!o.action) {
      if (jump) o.x -= o.v * 1.42 * worldDt;
      else if (!hunt) o.y += o.v * worldDt;
    }
    o.cx = o.x + (wave && !jump ? 32 * Math.sin(o.age * 3 + o.phase) : 0);
    if (Math.hypot(x - o.cx, y - o.y) < 29) {
      if (o.good) reward(o.cx,o.y);
      else damage();
      return false;
    }
    return o.x > -30 && o.y < 440 && (!(hunt || arena) || o.age < 5);
  });
  if (hp <= 0) end(false);
  else if (scored) {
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
  else if (backdrop?.naturalWidth) c.drawImage(backdrop, 0, 0, 720, 405);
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
  drawBoard();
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
  if (snake || paddle) c.scale(.63,.63);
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
  c.fillStyle = "#9ff";
  c.fillText(inv>0 ? "护盾" : magnet>0 ? "磁铁" : slow>0 ? "慢速" : "", 203, 36);
  c.fillStyle = "white";
  c.fillText(
    scored ? "★ " + score + " / " + target : "得分  " + Math.floor(t),
    320,
    36,
  );
  const phase = currentPhase();
  if (phase) c.fillText(phase.title, 465, 36, 140);
  c.fillText(Math.ceil(Math.max(0, seconds - t)) + " s", 642, 36);
  rect(13, 48, 694 * Math.max(0, 1 - t / seconds), 3, accent);
}
function frame(now) {
  try {
    if (playing && !paused) tick(Math.min(0.034, (now - last) / 1000));
    last = now;
    draw();
    requestAnimationFrame(frame);
  } catch (error) {
    console.error(error.message);
    fail();
  }
}
reset();
$("h1").textContent = title;
$("p").textContent = goal;
$("span").textContent = controls;
$("small").textContent = level.hint;
requestAnimationFrame(frame);

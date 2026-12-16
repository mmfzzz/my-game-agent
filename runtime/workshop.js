"use strict";
const $ = s => document.querySelector(s);
const {title, seconds, target, controls, asset, economy, phases = []} = level;
const {resources, actions} = economy;
const orders = actions.flatMap((a,i) => a.reward ? [i] : []);
let state, elapsed, last, running = false, paused = false, sound = false, audio;
const cells = resources.map(name => {
  const cell = document.createElement("div"), n = document.createElement("b");
  cell.append(name, n);
  $("#stock").append(cell);
  return n;
});
const buttons = actions.map((action, i) => {
  const button = document.createElement("button");
  const key = document.createElement("i"), recipe = document.createElement("small");
  key.textContent = i+1;
  button.append(key, action.label, recipe);
  if (action.upgrade) button.className = "upgrade";
  button.onclick = () => perform(i);
  $("#actions").append(button);
  return button;
});

function nextOrder() {
  const index = Math.floor(level.events[state.sales % level.events.length][0]*orders.length);
  state.order = orders[Math.min(index,orders.length-1)];
}
function reset() {
  state = {stock: resources.map(() => 0), coins:0, tier:0, sales:0, extra:0, moves:0};
  elapsed = 0;
  nextOrder();
  $("footer").textContent = controls;
  paint();
}
function paint() {
  const phase = phases[Math.min(phases.length-1, Math.floor(elapsed * phases.length/seconds))];
  state.extra = phase?.extra || 0;
  $("#phase").textContent = phase ? phase.title + " +" + state.extra + " 金" : "营业中";
  $("#clock").textContent = Math.max(0, Math.ceil(seconds-elapsed)) + " 秒";
  $("#order").textContent = actions[state.order].label;
  $("#cash").textContent = state.coins + " 金 · Lv." + (state.tier+1);
  $("#progress").textContent = state.sales + " / " + target + " 单";
  cells.forEach((cell,i) => cell.textContent = state.stock[i]);
  buttons.forEach((button,i) => {
    const a = actions[i];
    const parts = a.delta.flatMap((n,j) => n ? [resources[j]+(n>0?"+":"")+n] : []);
    if (a.reward) {
      button.classList.toggle("order", i===state.order);
      parts.push("+"+(a.reward+state.tier+state.extra)+" 金");
    }
    if (a.upgrade) parts.push(state.tier>=3 ? "已满级" : a.upgrade+" 金 · 每单 +1");
    button.lastChild.textContent = parts.join("  ");
    const preview = {...state, stock: [...state.stock]};
    button.disabled = !running || paused || !transact(i,preview);
  });
}
function perform(i) {
  if (!running || paused || !actions[i] || !transact(i,state)) return;
  state.moves++;
  if (actions[i].reward) nextOrder();
  $("footer").textContent = actions[i].label + " 完成 · " + level.hint;
  if (sound && audio) {
    const osc = audio.createOscillator(), gain = audio.createGain();
    osc.frequency.value = actions[i].reward ? 780 : 440;
    gain.gain.value = .06;
    gain.gain.exponentialRampToValueAtTime(.001,audio.currentTime+.12);
    osc.connect(gain).connect(audio.destination);
    osc.start(); osc.stop(audio.currentTime+.13);
  }
  paint();
  if (state.sales >= target) end(true);
}
function show(heading, description, action) {
  $("section").hidden = false;
  $("h1").textContent = heading;
  $("p").textContent = description;
  $("section span").textContent = level.hint;
  $("section button").textContent = action;
}
function end(win) {
  running = false;
  show(win ? "营业目标达成" : "打烊啦", "交付 "+state.sales+" 单 · 剩余 "+state.coins+" 金", "重新开始");
}
function advance(dt) {
  if (running && !paused) {
    const before = Math.floor(elapsed);
    elapsed += dt;
    if (Math.floor(elapsed)!==before) paint();
    if (elapsed>=seconds) end(false);
  }
}
function tick(now) {
  advance((now-last)/1000);
  last=now;
  requestAnimationFrame(tick);
}
$("section button").onclick = () => {
  if (!paused) reset();
  running = true;
  paused = false;
  $("section").hidden = true;
  last = performance.now();
  paint();
  window.focus();
};
$("#pause").onclick = () => {
  if (!running || paused) return;
  paused = true;
  show("已暂停",level.goal,"继续游戏");
};
$("#sound").onclick = () => {
  audio ||= new AudioContext();
  sound = !sound;
  $("#sound").textContent = sound ? "音效 开" : "音效 关";
};
window.addEventListener("keydown", e => {
  if (e.repeat) return;
  if (e.code==="KeyP") (paused ? $("section button") : $("#pause")).click();
  if (/^[1-6]$/.test(e.key)) perform(Number(e.key)-1);
});
$("header strong").textContent = title;
reset();
show(title,level.goal+" · "+controls,"开始游戏");
requestAnimationFrame(tick);
function ready() { parent.postMessage({type:"ready"},"*"); }
const visuals = [];
function loadVisual(el,name,movie=false) {
  visuals.push(new Promise((resolve,reject) => {
    el.hidden = false;
    el[movie ? "onloadeddata" : "onload"] = resolve;
    el.onerror = reject;
    el.src = name;
    if (movie) el.play().catch(()=>{});
  }));
}
if (asset && !asset.endsWith(".mp4")) {
  $("svg").style.display = "none";
  loadVisual($("#merchant"),asset);
}
const background = level.background || (asset?.endsWith(".mp4") ? asset : null);
if (background?.endsWith(".mp4")) loadVisual($("video"),background,true);
else if (background) loadVisual($("#backdrop"),background);
Promise.all(visuals).then(ready,()=>parent.postMessage({type:"fail"},"*"));

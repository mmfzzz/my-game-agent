const $ = (s) => document.querySelector(s),
  main = $("main");
const esc = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (v) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        v
      ],
  );
const shapes = {
  search: "M20 20l-5-5M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0",
  plus: "M12 4v16M4 12h16",
  play: "M6 4L20 12 6 20Z",
  right: "M9 5l7 7-7 7",
  left: "M15 5l-7 7 7 7",
  spark: "M10 4q0 8 8 8-8 0-8 9 0-9-8-9 8 0 8-8M19 2v6M16 5h6",
  upload: "M12 17V3M6 9l6-6 6 6M3 16v5h18v-5",
  expand: "M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6",
  game: "M7 6h10q4 0 5 11-1 5-6-1H8q-5 6-6 1Q3 6 7 6M6 11h4m-2-2v4m7-2h.2m2-2h.2",
  log: "M4 5h16M4 12h16M4 19h12",
  arrow: "M4 12h16m-7-7 7 7-7 7",
};
const icon = (k) =>
  `<svg width="19" height="19" viewBox="0 0 24 24" fill="${k === "play" ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${shapes[k]}"/></svg>`;
const logo = `<a class="logo" href="/"><svg width="38" height="34" viewBox="0 0 36 32" fill="#ff572d"><path d="M8 0h4v4H8zm16 0h4v4h-4zM12 4h12v4h8v4h4v12h-4v4h-8v-4H12v4H4v-4H0V12h4V8h8Z"/><path fill="white" d="M8 12h5v6H8zm15 0h5v6h-5z"/></svg>PixelPort</a>`;
const url = location.pathname,
  route = url.split("/")[1],
  id = url.split("/")[2],
  auth = ["login", "register"].includes(route);
let me, noticeTimer;
async function api(path, data) {
  const file = data instanceof File;
  const r = await fetch(
    "/api/" + path,
    data === undefined
      ? {}
      : {
          method: "POST",
          headers: {
            "X-Orbit": "1",
            "Content-Type": file
              ? data.type || "application/octet-stream"
              : "application/json",
          },
          body: file ? data : JSON.stringify(data),
        },
  );
  const body = await r.json();
  if (!r.ok) throw Error(body.error);
  return body;
}
function warn(e) {
  const box = $("#notice");
  box.textContent = e.message || e;
  box.hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => (box.hidden = true), 4600);
}
const art = (g) =>
  `<div class="art" style="--x:${(g.cover % 2) * 100}%;--y:${Math.floor(g.cover / 2) * 50}%"></div>`;
const date = (t) => new Date(t).toLocaleDateString("zh-CN");
async function boot() {
  me = await api("me");
  if (route === "create" && !me.user) {
    location.replace("/login");
    return;
  }
  $("nav").innerHTML =
    `${logo}<a class="navlink ${route ? "" : "active"}" href="/">发现游戏</a>${me.user ? '<a class="navlink" href="/create#history">我的作品</a>' : ""}<div class="spacer"></div>
 <a href="/create" class="btn primary small">${icon("plus")}创作游戏</a>${me.user ? `<span class="user">${esc(me.user.name)}</span><button id="logout" class="plain">退出</button>` : '<a href="/login" class="btn outline small">登录</a>'}`;
  if (me.user)
    $("#logout").onclick = async () => {
      await api("logout", {});
      location.href = "/";
    };
  if (auth) login();
  else if (route === "create") await create();
  else if (route === "play") await play();
  else await home();
}
async function home() {
  const games = await api("games");
  const features = games.filter((g) => g.owner.startsWith("seed-")).slice(0, 3);
  main.innerHTML = `<section id="hero"></section>
 <div class="row browse"><h2>探索游戏</h2><div class="spacer"></div><label class="search">${icon("search")}<input type="search" placeholder="搜索游戏、作者或标签" aria-label="搜索游戏"></label></div>
 <div class="row filters"><div id="tags"></div><select aria-label="排序"><option>最新发布</option><option>热门优先</option></select></div>
 <div class="grid"></div>`;
  let i = 0,
    filter = "全部";
  function feature() {
    const g = features[i];
    if (!g) {
      $("#hero").hidden = true;
      return;
    }
    $("#hero").innerHTML =
      `${art(g)}<div class="shade"></div><div class="promo"><b>${icon("spark")} 编辑精选</b><h1>${esc(g.title)}</h1><p>${esc(g.description)}</p><a class="btn primary" href="/play/${g.id}">${icon("play")}立即游玩</a></div>
   <div class="controls">${features.map((g, j) => `<button aria-label="精选 ${j + 1}" data-i="${j}" class="dot ${i === j ? "on" : ""}"></button>`).join("")}<button aria-label="上一个" class="round" data-i="${(i + features.length - 1) % features.length}">${icon("left")}</button><button class="round" aria-label="下一个" data-i="${(i + 1) % features.length}">${icon("right")}</button></div>`;
    document.querySelectorAll("[data-i]").forEach(
      (b) =>
        (b.onclick = () => {
          i = +b.dataset.i;
          feature();
        }),
    );
  }
  function render() {
    $("#tags").innerHTML = ["全部", "跳跃", "闪避", "收集", "接物", "打砖块", "贪吃蛇", "自由挑战"]
      .map(
        (tag) =>
          `<button class="chip ${tag === filter ? "chosen" : ""}">${tag}</button>`,
      )
      .join("");
    const term = $(".search input").value.trim().toLowerCase();
    const results = games.filter(
      (g) =>
        (filter === "全部" || g.tags.startsWith(filter)) &&
        [g.title, g.author, g.tags, g.description]
          .join(" ")
          .toLowerCase()
          .includes(term),
    );
    if ($("select").selectedIndex) results.sort((a, b) => b.plays - a.plays);
    $(".grid").innerHTML =
      results
        .map(
          (g) => `<a class="card" href="/play/${g.id}">
    <div class="thumb">${art(g)}<span>${icon("play")} ${g.plays}</span></div>
    <div class="info"><div class="row"><h3>${esc(g.title)}</h3><div class="spacer"></div>${g.tags
      .split(",")
      .map((tag) => `<small>${esc(tag)}</small>`)
      .join("")}</div>
    <p>${esc(g.description)}</p><div class="row by"><b style="--tone:${g.cover * 59 + 12}">${esc(g.author[0].toUpperCase())}</b>${esc(g.author)}<div class="spacer"></div>${date(g.published)}</div></div></a>`,
        )
        .join("") || "<p>没有匹配的游戏，试试其他关键词。</p>";
  }
  feature();
  render();
  $("#tags").onclick = (e) => {
    if (e.target.tagName === "BUTTON") {
      filter = e.target.textContent;
      render();
    }
  };
  $(".search input").oninput = render;
  $("select").onchange = render;
}
function login() {
  const reg = route === "register";
  main.innerHTML = `<div class="panel auth"><div class="banner">${art({ cover: 2 })}</div><form>
 <h2>${reg ? "注册创作者账号" : "欢迎回来"}</h2><p>登录后就可以创作、预览和发布游戏。</p>
 <label>邮箱<input required type="email" name="email" placeholder="you@example.com"></label>
 <label>密码<input type="password" required minlength="8" maxlength="128" name="password" placeholder="至少 8 位"></label>
 <button class="primary">${reg ? "注册并开始创作" : "登录"} ${icon("arrow")}</button>
 <a href="/${reg ? "login" : "register"}">${reg ? "已有账号？登录" : "没有账号？立即注册"}</a></form></div>`;
  $("form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api(route, Object.fromEntries(new FormData(e.target)));
      location.href = "/create";
    } catch (e) {
      warn(e);
    }
  };
}
let timer;
async function create() {
  const local = me.mode === "local";
  main.innerHTML = `<div class="row heading"><h2>创作工作室</h2><small>${local ? "本地规则模式 · 未连接模型" : esc(me.model) + " · 模型模式"}</small></div>
 <div class="studio"><aside><form class="panel pad"><div class="row"><h3 id="topic">想做一个什么游戏？</h3><div class="spacer"></div><button type="button" id="new" class="chip">新建</button></div>
 <div id="chat"></div>
 <textarea name="prompt" maxlength="1000" required placeholder="例如，做一个《极光之旅》，让企鹅在 40 秒内接住 12 颗冰晶。"></textarea>
 <div id="ideas">${["打砖块", "贪吃蛇", "自由挑战"].map((s, i) => `<button type="button" class="chip" data-idea="${i}">${s}</button>`).join("")}</div>
 <label class="upload">${icon("upload")}<span>上传素材（可选）</span><input type="file" accept="image/png,image/jpeg,image/webp,video/mp4,text/plain"></label><button type="button" id="clear" hidden>移除素材</button>
 <p>图片用作角色，MP4 用作背景（≤ 5 MB），TXT 补充创意（≤ 4 KB）。发布后游戏素材可公开访问。</p>
 <p>${local ? "试试跳跃、闪避、接住或收集，也可以指定护盾、时间、速度和生命。" : (me.vision ? "创意、文本及图片会传给模型服务。" : "模型接收文字创意与 TXT，图片和视频留在本地。")}</p>
 <button class="primary" id="generate">${icon("spark")}生成游戏</button></form>
 <section class="panel pad" id="history"><h3>我的作品</h3><div id="past"></div></section></aside>
 <section class="panel pad result"><div id="status"></div><div id="viewer"></div><div id="logs"></div></section></div>`;
  const file = $("input[type=file]"),
    prompt = $("textarea");
  let asset = null,
    active = null, parent = null;
  $("#new").onclick = () => {
    clearTimeout(timer);
    active = parent = null;
    $("#chat").innerHTML = $("#logs").innerHTML = $("#status").innerHTML = "";
    $("#viewer").innerHTML = '<div class="empty"><h2>新作品</h2><p>输入创意，或者选择左侧玩法。</p></div>';
    $("#generate").disabled = false;
    $("#generate").textContent = "生成游戏";
    $("#topic").textContent = "想做一个什么游戏？";
    prompt.value = "";
    prompt.placeholder = "描述新游戏的玩法与目标";
    $("#clear").click();
    prompt.focus();
  };
  file.onchange = () => {
    asset = null;
    $(".upload span").textContent = file.files[0]?.name || "上传素材（可选）";
    $("#clear").hidden = !file.files.length;
  };
  $("#clear").onclick = () => {
    file.value = "";
    file.onchange();
  };
  $("#ideas").onclick = (e) => {
    const i = e.target.dataset.idea;
    if (i !== undefined)
      prompt.value = [
        "《星际反弹》太空打砖块，45 秒获得 8 分，3 条命。",
        "《枫林长蛇》贪吃蛇，穿越枫谷，40 秒获得 8 分。",
        "《蓝海之心》海底自由挑战，有环绕障碍和磁铁，40 秒获得 10 分。",
      ][i];
  };
  async function history() {
    const tasks = await api("tasks");
    $("#past").innerHTML =
      tasks
        .map(
          (t) =>
            `<button data-id="${t.id}"><span>V${t.turn || 1} · ${esc(t.title || t.prompt)}</span><small>${t.published ? "已发布" : t.state === "succeeded" ? "草稿" : esc(t.state)}</small></button>`,
        )
        .join("") || "<p>暂无作品</p>";
    document
      .querySelectorAll("[data-id]")
      .forEach(
        (b) => (b.onclick = () => watch(b.dataset.id, true).catch(warn)),
      );
    return tasks;
  }
  async function watch(tid, load = false) {
    clearTimeout(timer);
    const changed = tid !== active;
    active = tid;
    if (changed) $("#viewer").innerHTML = "";
    const t = await api("tasks/" + tid);
    if (active !== tid) return;
    const done = t.state === "succeeded", failed = t.state === "failed";
    const last = t.conversation.at(-1);
    parent = done ? t.id : last.parent;
    $("#generate").disabled = !done && !failed;
    $("#generate").textContent = done ? "生成修改版" : failed ? "重新生成" : "正在生成…";
    $("#topic").textContent = parent ? "继续修改作品" : "想做一个什么游戏？";
    if (load || done || failed) {
      prompt.placeholder = parent ? "比如改成 45 秒，每 6 秒获得护盾，其他保持不变" : "描述玩法、主题和目标";
      prompt.value = done ? "" : t.prompt;
      file.value = "";
      asset = t.asset;
      $("#clear").hidden = !asset;
      $(".upload span").textContent = asset
        ? "沿用已上传素材"
        : "上传素材（可选）";
    }
    const thread = $("#chat");
    thread.innerHTML = t.conversation.map(m =>
      `<div class="turn">V${m.turn} · ${esc(m.prompt)}</div>` +
      (m.title ? `<p><b>${esc(m.title)}</b> · ${esc(m.description)}</p>` : "")).join("");
    thread.scrollTop = thread.scrollHeight;
    const agents = ["Planner","Balance","Coder","Builder","Tester","Publisher"];
    const steps = ["规划","平衡","编程","构建","试玩","保存"];
    const i = agents.indexOf(t.step);
    const usage = t.usage;
    const total = name => usage.some(r => r[name] == null) ? null : usage.reduce((n,r) => n+r[name],0);
    const cost = total("usd");
    const meter = usage.length ? `<details class="meter"><summary>${usage.length} 次调用 · 输入 ${total("incoming") ?? "未知"} / 输出 ${total("outgoing") ?? "未知"} tokens · ${cost == null ? "费用未知" : "约 $" + cost.toFixed(6)}</summary>` +
      usage.map(r => `<p>${esc(r.role)} · ${esc(r.model)} · ${r.incoming ?? "?"} → ${r.outgoing ?? "?"} tokens</p>`).join("") + "</details>" : "";
    $("#status").innerHTML =
      `<div class="row"><h3>${esc(t.step)}</h3><div class="spacer"></div><small>V${last.turn} · ${done ? "已完成" : failed ? "未通过" : "生成中"}</small></div>
      <div class="steps">${steps.map((s,k)=>`<span class="${done || k<i ? "ok" : k===i ? "now" : ""}">${s}</span>`).join("")}</div>`;
    $("#logs").innerHTML =
      `<h4>生成记录 · ${t.mode === "local" ? "本地规则 · 无模型费用" : "模型"}</h4>${meter}` +
      t.logs
        .map(
          (l) =>
            `<div class="log"><strong>${esc(l.agent)}</strong><span>${esc(l.detail)}</span><time>+${((l.at-t.created)/1000).toFixed(1)}s</time></div>`,
        )
        .join("") +
      (t.manifest
        ? `<a class="source" href="${esc(me.origin + "/" + t.manifest)}" target="_blank" rel="noreferrer">查看 manifest.json ↗</a>　<a class="source" href="${esc(me.origin + "/" + t.manifest.replace("manifest.json","logic.js"))}" target="_blank" rel="noreferrer">查看 logic.js ↗</a>`
        : "");
    if (t.state === "succeeded") {
      $("#viewer").innerHTML =
        `<div class="stage"></div><div class="row"><a class="btn outline" href="/play/${tid}">独立预览</a><div class="spacer"></div>${t.published ? '<a href="/">已发布 · 返回首页</a>' : '<button class="primary" id="publish" disabled>发布到首页</button>'}</div>`;
      const button = $("#publish");
      mount(tid, $(".stage"), () => {
        if (button) button.disabled = false;
      });
      if (button)
        button.onclick = async () => {
          try {
            await api("games/" + tid + "/publish", {});
            location.href = "/";
          } catch (e) {
            warn(e);
          }
        };
      await history();
    } else if (t.state === "failed") {
      $("#viewer").innerHTML =
        `<p>${esc(t.error)}</p><button id="retry">重新生成</button>`;
      $("#retry").onclick = () => $("form").requestSubmit();
      await history();
    } else timer = setTimeout(() => watch(tid).catch(warn), 350);
  }
  $("form").onsubmit = async (e) => {
    e.preventDefault();
    const b = $("#generate");
    b.disabled = true;
    try {
      if (file.files[0] && !asset) {
        if (file.files[0].size > 5242880) throw Error("素材不能超过 5 MB");
        asset = (await api("assets", file.files[0])).id;
      }
      const t = await api("tasks", { prompt: prompt.value, asset, parent });
      await watch(t.id);
      await history();
    } catch (e) {
      warn(e);
      b.disabled = false;
    }
  };
  $("#viewer").innerHTML =
    `<div class="empty"><div class="banner">${art({ cover: 1 })}</div><h2>游戏预览</h2><p>写下创意，生成后可以在这里试玩和发布。</p></div>`;
  const tasks = await history();
  if (tasks.length) await watch(tasks[0].id, true);
  if (location.hash) $("#history").scrollIntoView();
}
async function mount(id, box, loaded) {
  box.textContent = "正在读取游戏文件…";
  const frame = document.createElement("iframe");
  let timeout,
    done = false;
  function finish(ok) {
    if (done) return;
    done = true;
    clearTimeout(timeout);
    window.removeEventListener("message", receive);
    if (!box.isConnected) return;
    if (ok) {
      frame.hidden = false;
      box.firstChild.remove();
      loaded?.();
      console.log("[Play] ready", frame.src);
    } else {
      box.innerHTML =
        "<div>游戏加载失败，请检查存储服务。 <button>重试</button></div>";
      box.querySelector("button").onclick = () => mount(id, box, loaded);
    }
  }
  function receive(e) {
    if (
      e.source === frame.contentWindow &&
      e.origin === "null" &&
      ["ready", "fail"].includes(e.data?.type)
    )
      finish(e.data.type === "ready");
  }
  try {
    const game = await api("games/" + id);
    const source = me.origin + "/" + game.manifest;
    const res = await fetch(source, { signal: AbortSignal.timeout(8000) });
    const manifest = await res.json();
    if (manifest.protocol !== 1 || manifest.entry !== "index.html")
      throw Error();
    frame.title = game.title;
    frame.hidden = true;
    frame.sandbox = "allow-scripts";
    frame.src = new URL(manifest.entry, source).href;
    window.addEventListener("message", receive);
    timeout = setTimeout(() => finish(false), 12000);
    box.append(frame);
  } catch {
    finish(false);
  }
}
async function play() {
  const g = await api("games/" + id);
  main.innerHTML = `<div class="play"><a href="/" class="back">${icon("left")}返回首页</a>
 <div class="stage"></div><div class="row"><h2>${esc(g.title)}</h2><div class="spacer"></div>
 <button class="outline" id="restart">重新开始</button><button class="outline" id="full">${icon("expand")} 全屏</button></div>
 <p>${esc(g.author)} · ${esc(g.tags)} · ${g.plays} 次游玩</p><p>${esc(g.description)}</p>
 <a class="source" href="${esc(me.origin + "/" + g.manifest)}" target="_blank" rel="noreferrer">查看远端游戏清单 ↗</a></div>`;
  const box = $(".stage");
  $("#restart").onclick = () => mount(id, box);
  $("#full").onclick = () => box.requestFullscreen().catch(warn);
  mount(id, box, () => api("games/" + id + "/play", {}).catch(warn));
}
boot().catch((e) => {
  main.innerHTML = `<h2>${esc(e.message)}</h2><a href="/">返回首页</a>`;
});

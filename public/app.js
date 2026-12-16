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
  share: "M9 15l6-6M10 6l1-1a5 5 0 0 1 7 7l-2 2M14 18l-1 1a5 5 0 0 1-7-7l2-2",
  heart: "M20.8 4.9a5.5 5.5 0 0 0-7.8 0l-1 1-1-1a5.5 5.5 0 1 0-7.8 7.8L12 21.2l8.8-8.5a5.5 5.5 0 0 0 0-7.8Z",
  save: "M5 5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16l-7-5-7 5Z",
  chat: "M21 11.5a9 8.5 0 0 1-9 8.5 10 10 0 0 1-4-.9L3 21l1.3-4.9A8.5 8.5 0 0 1 3 11.5a9 8.5 0 0 1 18 0ZM8 12h.1m3.9 0h.1m3.9 0h.1",
  close: "M6 6l12 12M6 18 18 6",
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
            ...(file ? {"X-Filename":encodeURIComponent(data.name.slice(0,120))} : {}),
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
  if (["studio","create"].includes(route) && !me.user) {
    location.replace(route==="studio" ? "/login?back="+encodeURIComponent(url) : "/login");
    return;
  }
  $("nav").innerHTML =
    `${logo}<a class="navlink ${route ? "" : "active"}" href="/">发现游戏</a><a class="navlink rankingLink ${route==="rankings"?"active":""}" href="/rankings">排行榜</a>${me.user ? `<a class="navlink studioLink ${route==="studio"?"active":""}" href="/studio">工作台</a>` : ""}<div class="spacer"></div>
 <a href="/create" class="btn primary small">${icon("plus")}创作游戏</a>${me.user ? `<a class="user" href="/profile/${me.user.id}" title="我的主页"><span>${esc(me.user.name)}</span><b>我的主页</b></a><button id="logout" class="plain">退出</button>` : '<a href="/login" class="btn outline small">登录</a>'}`;
  if (me.user)
    $("#logout").onclick = async () => {
      await api("logout", {});
      location.href = "/";
    };
  if (auth) login();
  else if (route === "create") await create();
  else if (route === "studio") {
    const {openStudio} = await import("/studio.js");
    await openStudio({api,main,esc,art,icon,mount,warn,id});
  }
  else if (["profile","game","rankings"].includes(route)) {
    const {openCommunity} = await import("/social.js");
    await openCommunity({api,main,esc,art,icon,warn,id,route,me,date,bindDiscussion,bindRemix});
  }
  else if (route === "play") await play();
  else await home();
}
async function home() {
  let games = await api("games");
  let features = [], i = 0, filter = "全部", tab = "all", revision = 0;
  const pending = new Set();
  main.innerHTML = `<section id="hero"></section>
    <div class="row browse">
      <div class="views" role="group" aria-label="浏览方式">
        <button data-view="all">探索游戏</button>
        <button data-view="picks">${icon("spark")}为你推荐</button>
        <button data-view="saved">${icon("save")}我的收藏<span id="savedCount"></span></button>
      </div>
      <label class="search">${icon("search")}<input type="search" placeholder="搜索游戏、作者或标签" aria-label="搜索游戏"></label>
    </div>
    <div class="row filters"><div id="tags"></div>
      <select aria-label="排序"><option>最新发布</option><option>热门优先</option><option>最多点赞</option></select>
    </div>
    <p id="why" hidden></p><div class="grid"></div>
    <dialog id="discussion" aria-labelledby="discussionTitle">
      <div class="row discussionHead"><div><h3 id="discussionTitle"></h3><p id="commentCount"></p></div>
        <button class="close" aria-label="关闭评论">${icon("close")}</button></div>
      <div class="thread"><div id="messages"></div><button id="more" hidden>加载更多</button></div>
      <div id="composer"></div>
    </dialog>`;
  const modal = $("#discussion");
  const loginLink = (target) => "/login?home=" + encodeURIComponent(target);
  function feature() {
    const g = features[i];
    $("#hero").hidden = !g;
    if (!g) return;
    $("#hero").innerHTML =
      `${art(g)}<div class="shade"></div><div class="promo"><b>${icon("spark")} ${me.user ? "为你推荐" : "精选游戏"} · ${esc(g.reason)}</b><h1>${esc(g.title)}</h1><p>${esc(g.description)}</p><a class="btn primary" href="/play/${g.id}">立即游玩</a></div>
       <div class="controls">${features.map((g, j) => `<button aria-label="精选 ${j+1}" data-i="${j}" class="dot ${i === j ? "on" : ""}"></button>`).join("")}
       <button aria-label="上一个" class="round" data-i="${(i+features.length-1)%features.length}">${icon("left")}</button>
       <button aria-label="下一个" class="round" data-i="${(i+1)%features.length}">${icon("right")}</button></div>`;
  }
  $("#hero").onclick = e => {
    const b = e.target.closest("[data-i]");
    if (b) { i = Number(b.dataset.i); feature(); }
  };

  function buttons(g) {
    const liked = g.liked ? "取消点赞" : "点赞", saved = g.saved ? "取消收藏" : "收藏";
    return `<div class="actions">
      <button data-action="like" aria-label="${liked}" title="${liked}" aria-pressed="${g.liked}" ${pending.has(g.id+"like") ? "disabled" : ""}>${icon("heart")}${g.likes || "点赞"}</button>
      <button data-action="comments" aria-label="评论" title="评论">${icon("chat")}${g.comments || "评论"}</button>
      <button data-action="save" aria-label="${saved}" title="${saved}" aria-pressed="${g.saved}" ${pending.has(g.id+"save") ? "disabled" : ""}>${icon("save")}${g.saved ? "已收藏" : "收藏"}</button>
    </div>`;
  }

  function render() {
    const count = games.filter(g => g.saved).length;
    $("#savedCount").textContent = count || "";
    $(".views").querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", b.dataset.view === tab));
    $("select").hidden = tab === "picks";
    $("#why").hidden = tab !== "picks";
    $("#why").textContent = me.user
      ? "根据你的点赞、收藏、评论和游玩记录推荐，互动较少时优先展示社区热门游戏。"
      : "先看看社区热门游戏。登录后，你的互动会影响推荐顺序。";
    $("#tags").innerHTML = ["全部","跳跃","闪避","收集","接物","打砖块","贪吃蛇","自由挑战","模拟经营"]
      .map(tag => `<button class="chip ${tag === filter ? "chosen" : ""}">${tag}</button>`).join("");
    const term = $(".search input").value.trim().toLowerCase();
    const results = games.filter(g => (tab !== "saved" || g.saved) &&
      (filter === "全部" || g.tags.startsWith(filter)) &&
      [g.title, g.author, g.tags, g.description].join(" ").toLowerCase().includes(term));
    if (tab === "picks") results.sort((a,b) => a.rank - b.rank);
    else if ($("select").selectedIndex === 1) results.sort((a,b) => b.plays - a.plays);
    else if ($("select").selectedIndex === 2) results.sort((a,b) => b.likes - a.likes);
    $(".grid").innerHTML = results.map(g =>
      `<article class="tile" data-game="${g.id}">
       <a class="card" href="/play/${g.id}">
         <div class="thumb">${art(g)}<span>${icon("play")} ${g.plays}</span>${tab === "picks" ? `<b class="reason">${esc(g.reason)}</b>` : ""}</div>
         <div class="info"><div class="row"><h3>${esc(g.title)}</h3><div class="spacer"></div>${g.tags.split(",").map(tag=>`<small>${esc(tag)}</small>`).join("")}</div>
           <p>${esc(g.description)}</p></div>
       </a><div class="row by">
         <a class="row creatorLink" href="/profile/${g.owner}"><b style="--tone:${g.cover*59+12}">${esc(Array.from(g.author)[0]?.toUpperCase())}</b><span>${esc(g.author)}</span></a>
         <time>${date(g.published)}</time><div class="spacer"></div>
         <a class="row detailLink" href="/game/${g.id}">详情${icon("right")}</a>
       </div>${buttons(g)}</article>`).join("") ||
       `<div class="emptyFeed">${tab === "saved" && !count ? "还没有收藏，点击游戏卡片上的「收藏」即可保存。" : "没有匹配的游戏，试试其他关键词。"}</div>`;
  }
  function sync() {
    features = [...games].sort((a,b) => a.rank-b.rank).slice(0,3);
    i = 0;
    feature();
    render();
  }
  async function refresh() {
    const sequence = ++revision;
    const fresh = await api("games");
    if (sequence === revision) { games = fresh; sync(); }
  }
  function switchView(value) {
    if (value === "saved" && !me.user) {
      location.href = loginLink("saved");
      return;
    }
    tab = value;
    filter = "全部";
    $(".search input").value = "";
    render();
  }
  $(".views").onclick = e => {
    const b = e.target.closest("[data-view]");
    if (b) switchView(b.dataset.view);
  };
  $("#tags").onclick = e => {
    if (e.target.tagName === "BUTTON") { filter = e.target.textContent; render(); }
  };
  $(".search input").oninput = render;
  $("select").onchange = render;
  $(".grid").onclick = async e => {
    const b = e.target.closest("[data-action]");
    if (!b) return;
    const gid = b.closest(".tile").dataset.game;
    const kind = b.dataset.action;
    const g = games.find(item => item.id === gid);
    if (kind === "comments") return openDiscussion(g);
    if (!me.user) { location.href = loginLink(gid); return; }
    const key = gid+kind;
    if (pending.has(key)) return;
    pending.add(key);
    b.disabled = true;
    try {
      const enabled = !(kind === "like" ? g.liked : g.saved);
      const result = await api("games/"+gid+"/reaction", {kind, enabled});
      g[kind === "like" ? "liked" : "saved"] = enabled;
      g.likes = result.likes;
      await refresh();
    } catch (error) {
      warn(error);
    } finally {
      pending.delete(key);
      render();
      document.querySelector(`[data-game="${gid}"] [data-action="${kind}"]`)?.focus({preventScroll:true});
    }
  };

  const openDiscussion = bindDiscussion(modal,loginLink,refresh,(gid,count)=>{
    const local = games.find(game => game.id === gid);
    if (local && local.comments !== count) {
      local.comments = count;
      render();
    }
  });
  sync();
  const target = location.hash.slice(1);
  if (target === "saved") switchView("saved");
  const selected = games.find(g => g.id === target || "comments-"+g.id === target);
  if (selected) {
    document.querySelector(`[data-game="${selected.id}"]`).scrollIntoView({block:"center"});
    if (target.startsWith("comments-")) openDiscussion(selected);
  }
  if (target) history.replaceState(null,"","/");
  window.addEventListener("pageshow", event => {
    if (event.persisted) location.reload();
  });
}
function bindDiscussion(modal, loginLink, refresh = () => {}, setCount = () => {}) {
  let session = 0;
  if (modal) $(".close").onclick = () => modal.close();
  if (modal) modal.onclose = () => { session++; };
  return function openDiscussion(g) {
    const current = ++session, path = "games/"+g.id+"/comments";
    const valid = () => (!modal || modal.open) && current === session;
    const messages = $("#messages"), more = $("#more");
    if (modal) $("#discussionTitle").textContent = g.title;
    $("#commentCount").textContent = "正在读取评论…";
    messages.innerHTML = "";
    more.hidden = true;
    $("#composer").innerHTML = me.user
      ? `<form id="commentForm"><textarea placeholder="分享你的游玩感受…" maxlength="500" required aria-label="评论内容"></textarea>
        <div class="row"><span>0 / 500</span><button class="small primary">发表评论</button></div><p role="alert"></p></form>`
      : `<a class="btn primary small" href="${loginLink("comments-"+g.id)}">登录后发表评论</a>`;
    modal?.showModal();
    const form = $("#commentForm");
    let cursor = null, loading = 0;
    async function read(append=false) {
      const request = ++loading;
      more.disabled = true;
      try {
        const data = await api(path + (append ? "?before="+cursor : ""));
        if (!valid() || request !== loading) return;
        $("#commentCount").textContent = data.count + " 条评论";
        if (!append) {
          messages.innerHTML = "";
          $(".thread").scrollTop = 0;
        }
        for (const c of data.items) {
          messages.insertAdjacentHTML("beforeend", `<article class="comment">
            <div class="row"><strong><a href="/profile/${c.owner}">${esc(c.author)}</a></strong>${c.mine ? "<small>我</small>" : ""}
              <time>${new Date(c.created).toLocaleString("zh-CN",{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"})}</time>
              ${c.mine ? `<button data-remove="${c.id}">删除</button>` : ""}</div><p>${esc(c.body)}</p></article>`);
        }
        if (!data.count) messages.innerHTML = '<p class="noComments">还没有评论，来聊聊这款游戏吧。</p>';
        cursor = data.next;
        more.hidden = !cursor;
        setCount(g.id, data.count);
      } catch (error) {
        if (!valid() || request !== loading) return;
        $("#commentCount").textContent = error.message;
        more.hidden = false;
      } finally {
        if (valid() && request === loading) {
          more.disabled = false;
          more.textContent = cursor ? "加载更多" : "重试";
        }
      }
    }
    more.onclick = () => read(!!cursor);
    async function update(url, body, button) {
      button.disabled = true;
      try {
        await api(url, body);
        if (valid()) {
          if (url === path) { form.reset(); form.querySelector("span").textContent = "0 / 500"; }
          form.querySelector("p").textContent = "";
          await read();
        }
        await refresh();
      } catch (error) {
        if (valid()) form.querySelector("p").textContent = error.message;
        else warn(error);
      } finally {
        button.disabled = false;
      }
    }
    messages.onclick = e => {
      const b = e.target.closest("[data-remove]");
      if (b && confirm("删除这条评论？")) update(path+"/"+b.dataset.remove+"/delete", {}, b);
    };
    if (form) {
      const input = form.querySelector("textarea");
      input.oninput = () => { form.querySelector("span").textContent = input.value.length + " / 500"; };
      form.onsubmit = e => {
        e.preventDefault();
        const text = input.value.trim();
        if (!text) { form.querySelector("p").textContent = "请输入评论内容"; return; }
        input.readOnly = true;
        update(path, {text}, form.querySelector("button")).finally(() => { input.readOnly = false; });
      };
    }
    read();
  };
}
function login() {
  const reg = route === "register";
  const requestPath = new URLSearchParams(location.search).get("back");
  const returnTo = /^\/(?:(?:studio|play|game)(?:\/[a-f0-9-]{36})?|profile\/(?:[a-f0-9-]{36}|seed-[a-zA-Z0-9]+))$/.test(requestPath) ? requestPath : "";
  const back = new URLSearchParams(location.search).get("home");
  const target = /^(saved|(?:comments-)?[a-f0-9-]{36})$/.test(back) ? back : "";
  main.innerHTML = `<div class="panel auth"><div class="banner">${art({ cover: 2 })}</div><form>
 <h2>${reg ? "注册创作者账号" : "欢迎回来"}</h2><p>${target ? "登录后即可点赞、收藏游戏和发表评论。" : "登录后就可以创作、预览和发布游戏。"}</p>
 <label>邮箱<input required type="email" name="email" placeholder="you@example.com"></label>
 <label>密码<input type="password" required minlength="8" maxlength="128" name="password" placeholder="至少 8 位"></label>
 <button class="primary">${reg ? (target ? "注册并返回首页" : returnTo ? "注册并返回" : "注册并开始创作") : "登录"} ${icon("arrow")}</button>
 <a href="/${reg ? "login" : "register"}${target ? "?home="+target : returnTo ? "?back="+encodeURIComponent(returnTo) : ""}">${reg ? "已有账号？登录" : "没有账号？立即注册"}</a></form></div>`;
  $("form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api(route, Object.fromEntries(new FormData(e.target)));
      location.href = target ? "/#"+target : returnTo || "/create";
    } catch (e) {
      warn(e);
    }
  };
}
let timer;
function planSummary(workflow) {
  if (!workflow) return "";
  const {objective, requirements:r, nodes} = workflow;
  const details = [r.mode, r.seconds+" 秒", r.goal, r.lives && r.lives+" 条命", r.stages+" 阶段"].filter(Boolean);
  const states = {pending:"等待",running:"执行中",done:"完成",failed:"失败",skipped:"已跳过"};
  const chips = nodes.map(n => {
    const duration = n.finished ? " · "+((n.finished-n.started)/1000).toFixed(2)+"s" : "";
    const hint = n.needs.length ? "依赖 "+n.needs.join("、") : "可并行执行";
    return `<span class="${n.state}" title="${esc(hint)}">${esc(n.label)}<em>${states[n.state]}${duration}</em></span>`;
  }).join("");
  return `<div class="mission"><strong>执行计划</strong> ${esc(objective)}
    <p>${esc(details.join(" · "))}</p>
    ${workflow.brief ? `<p class="brief">${esc(workflow.brief)}</p>` : ""}
    <div class="jobs">${chips}</div></div>`;
}

function qualityReport(doc) {
  if (!doc) return "";
  const states = {planning:"提取需求",testing:"验证中",repairing:"修复中",failed:"未通过",passed:"通过"};
  const policies = {idle:"静置对照",normal:"普通策略",expert:"进阶策略"};
  if (doc.adjustments.some(s => s.startsWith("范围调整"))) states.passed = "按调整后的目标通过";
  const last = doc.attempts.at(-1);
  const metrics = last?.metrics;
  const summary = metrics?.runs ? "主动策略 " + metrics.wins + "/2 通关 · " + metrics.difficulty : "";
  const rounds = doc.attempts.map(a => {
    const checks = a.checks.map(c => `<li class="${c.passed ? "met" : "miss"}">
      <strong>${c.passed ? "✓" : "×"} ${esc(c.label)}</strong>
      <span>${c.passed ? esc(c.actual) : "要求 " + esc(c.expected) + "，实际 " + esc(c.actual)}</span></li>`).join("");
    const triggers = (a.metrics.effects || []).map(r =>
      `<p>${esc(r.name)} · ${r.expected ? "实际触发 "+esc(r.observed)+" / 应触发 "+esc(r.expected)+" 次" : "本轮未达到触发条件，仅核对了规则"}</p>`).join("");
    const trials = a.metrics.runs?.map(r => `<tr><th scope="row">${policies[r.policy]}</th>
      <td>${esc(r.seconds)}s</td><td>${esc(r.points)}</td><td>${esc(r.inputs)}</td>
      <td class="${r.win ? "met" : ""}">${esc(r.outcome)}</td></tr>`).join("");
    return `<details ${a === last ? "open" : ""}><summary>第 ${esc(a.number)} 轮 · ${a.category==="pass" ? "通过" : "未通过"}${a.action ? " → "+esc(a.action) : ""}</summary>
      <p>${esc(a.report)}</p>
      ${checks ? '<ul>'+checks+'</ul>' : ""}
      ${triggers}
      ${trials ? `<table><thead><tr><th>策略</th><th>用时</th><th>成绩</th><th>操作</th><th>结果</th></tr></thead>
        <tbody>${trials}</tbody></table><small>同一关卡的模拟对局，成绩为得分、生存秒数或订单数。通关情况仅供参考。</small>` : ""}
    </details>`;
  }).join("");
  return `<section id="qaReport" aria-label="需求验收与试玩"><h4>需求验收与试玩 <span class="${doc.status==="passed" ? "met" : "miss"}">${states[doc.status]}</span></h4>
    ${summary ? "<strong>"+esc(summary)+"</strong>" : ""}
    ${doc.adjustments.map(x=>"<p>"+esc(x)+"</p>").join("")}
    ${rounds}${doc.error ? '<p class="miss">'+esc(doc.error)+'</p>' : ""}
  </section>`;
}

const artRoles = {actor:"角色",background:"背景",reference:"仅作参考"};
const thumb = item => `<img loading="lazy" src="/api/assets/${encodeURIComponent(item.id)}/preview" alt="${esc(item.name)}">`;
function swatches(item) {
  return item.palette.filter(c=>/^#[a-f0-9]{6}$/i.test(c)).map(c=>`<i style="background:${c}" title="${c}"></i>`).join("");
}
function mediaFacts(item) {
  const facts = item.kind === "video" ? `${item.keyframes.length} 张关键帧 · ${item.movement}` :
    `${item.width} × ${item.height} · ${item.alpha ? "含透明" : "不透明"}`;
  return [facts,item.layout].filter(Boolean).join(" · ");
}
function artReport(doc) {
  if (!doc?.design) return "";
  const cards = Object.entries(doc.items || {}).map(([role,item])=>
    `<div class="artResult ${role}">${thumb(item)}<b>${artRoles[role]}</b>
      <span>${esc(mediaFacts(item))}</span><div>${swatches(item)}</div></div>`).join("");
  return `<section class="artReport"><h4>美术与素材 · ${esc(doc.method)}</h4>
    <p>${esc(doc.design.summary)}</p><div class="artGallery">${cards}</div>
    <p>${esc([doc.sprite,...doc.checks].filter(Boolean).join(" · "))}</p>
    ${doc.warning ? "<p>"+esc(doc.warning)+"</p>" : ""}
    <p>${doc.sent ? "本轮已提交缩略图供视觉模型分析" : "本轮未向模型发送图片或视频"}</p></section>`;
}
function artControls(local) {
  return `<div class="artTools">
    <div class="row"><strong>像素美术</strong><div class="spacer"></div>
    <button type="button" id="library" class="chip">我的素材库</button></div>
    <div id="slots"></div>
    <p>${local ? "本地绘制会根据创意与色板生成素材。" : "选择生成后，AI 设计配色与造型，系统绘制像素图。"} 角色和背景将随游戏发布，参考素材仅用于分析。</p>
    <label class="artUse">上传用途<select id="useAs"><option value="auto">自动匹配</option>
    <option value="actor">角色图片</option><option value="background">场景背景</option>
    <option value="reference">仅作参考</option></select></label>
    <label class="upload">${icon("upload")}<span>上传图片、MP4 或 TXT</span>
    <input type="file" accept="image/png,image/jpeg,image/webp,video/mp4,text/plain"></label>
    <span id="textAsset"></span><button type="button" id="clear" hidden>清空素材</button>
    <p>图片和 MP4 ≤ 5 MB，TXT ≤ 4 KB。自动匹配将图片用作角色、视频用作背景。上传后图片和视频保存至私有素材库。</p>
    <p>${local ? "当前仅在本机分析。" : "创意、TXT 及所选素材的色彩和变化统计可发给模型。默认不发送画面。"}</p>
    ${!local && me.vision ? '<label class="consent"><input type="checkbox" id="vision">本次允许向视觉模型发送所选图片缩略图和视频关键帧</label>' : ""}
  </div>
  <dialog id="mediaLibrary"><div class="row"><h3>我的素材库</h3><div class="spacer"></div>
    <button type="button" class="chip" id="closeLibrary">关闭</button></div>
    <p>选择用途即可替换当前素材，不影响已保存的作品。</p>
    <div id="assetsGrid"></div><button type="button" class="chip" id="moreAssets" hidden>查看更多</button>
  </dialog>`;
}
function setupArt(local) {
  let items = {}, slots = {}, currentPage = [], cursor = 0;
  const box = $("#mediaLibrary");
  function render() {
    $("#slots").innerHTML = Object.keys(artRoles).map(role => {
      const id = slots[role], item = items[role], generate = id === "generate";
      if (role==="reference" && !id) return "";
      return `<div class="artSlot">
        <div class="mini">${item ? thumb(item) : icon(generate ? "spark" : "upload")}</div>
        <div><b>${artRoles[role]}</b><span>${generate ? "随游戏生成" : esc(item?.name || "内置素材")}</span></div>
        ${role!=="reference" ? `<button type="button" id="gen-${role}" data-gen="${role}" aria-pressed="${generate}">${generate?"已选生成":(local?"本地绘制":"AI 生成")}</button>` : ""}
        ${id && !generate ? `<button type="button" data-remove="${role}" aria-label="移除${artRoles[role]}">×</button>` : ""}
        </div>`;
    }).join("");
    $("#clear").hidden = !Object.values(slots).some(v=>v && v!=="generate") && !$("#textAsset").textContent;
  }
  function set(role,item) {
    if ($("#vision")) $("#vision").checked = false;
    if (role==="actor" && item?.kind==="video") throw Error("视频只能作为背景或参考");
    slots[role] = item?.id || "";
    items[role] = item;
    render();
  }
  function restore(doc) {
    slots = {...doc?.slots};
    items = {...doc?.items};
    if ($("#vision")) $("#vision").checked = false;
    $("#useAs").value = "auto";
    render();
  }
  $("#slots").onclick = e => {
    const data = e.target.closest("button")?.dataset;
    if (data?.remove) set(data.remove,null);
    if (data?.gen) {
      const role = data.gen;
      if ($("#vision")) $("#vision").checked = false;
      slots[role] = slots[role]==="generate" ? "" : "generate";
      items[role] = null;
      render();
    }
  };
  async function library(more) {
    const results = await api("assets?before="+(more?cursor:0));
    cursor = results.at(-1)?.cursor || 0;
    currentPage = more ? currentPage.concat(results) : results;
    $("#moreAssets").hidden = results.length<24;
    $("#assetsGrid").innerHTML = currentPage.map((item,index)=>
      `<article>${thumb(item)}<b>${esc(item.name)}</b><span>${esc(mediaFacts(item))} · ${esc(item.tone)}</span>
       <div>${swatches(item)}</div>
       <div class="row">${Object.keys(artRoles).filter(r=>r!=="actor"||item.kind!=="video").map(role=>
        `<button type="button" data-item="${index}" data-role="${role}">${artRoles[role]}</button>`).join("")}</div></article>`).join("") ||
        "<p>上传图片、视频或生成美术资源后，可在这里重复使用。</p>";
    if (!box.open) box.showModal();
  }
  $("#assetsGrid").onclick = e => {
    if (!e.target.dataset.role) return;
    set(e.target.dataset.role,currentPage[e.target.dataset.item]);
    box.close();
  };
  $("#library").onclick = () => library(false).catch(warn);
  $("#moreAssets").onclick = () => library(true).catch(warn);
  $("#closeLibrary").onclick = () => box.close();
  restore(null);
  return {restore,set, request:()=>({...slots,vision:!!$("#vision")?.checked})};
}

async function create() {
  const local = me.mode === "local";
  main.innerHTML = `<div class="row heading"><h2>创作工作室</h2><small>${local ? "本地规则模式 · 未连接模型" : esc(me.model) + " · 模型模式"}</small></div>
 <div class="studio"><aside><form class="panel pad"><div class="row"><h3 id="topic">想做一个什么游戏？</h3><div class="spacer"></div><button type="button" id="new" class="chip">新建</button></div>
 <div id="chat"></div>
 <textarea name="prompt" maxlength="1000" required placeholder="例如，做一个《极光之旅》，让企鹅在 40 秒内接住 12 颗冰晶。"></textarea>
 <div id="ideas">${["打砖块", "贪吃蛇", "自由挑战", "经营咖啡店"].map((s, i) => `<button type="button" class="chip" data-idea="${i}">${s}</button>`).join("")}</div>
 ${artControls(local)}
 <button class="primary" id="generate">${icon("spark")}生成游戏</button>
 <div id="noteBar"><button type="button" class="chip" id="saveNote">保存创意草稿</button><span role="status"></span>
 <a href="/studio#notes">我的草稿</a></div></form>
 <section class="panel pad" id="history"><h3>我的作品</h3><div id="past"></div></section></aside>
 <section class="panel pad result"><div id="status"></div><div id="viewer"></div><div id="logs"></div></section></div>`;
  const file = $("input[type=file]"),
    prompt = $("textarea");
  const visuals = setupArt(local);
  let uploadRun = 0, note = null;
  const query = new URLSearchParams(location.search);
  const setNote = data => {
    note = data;
    $("#saveNote").textContent = note ? "更新创意草稿" : "保存创意草稿";
    $("#noteBar span").textContent = "";
  };
  $("#saveNote").onclick = async e=>{
    const b=e.currentTarget;
    if ($("#generate").disabled) return warn("请等待素材或生成任务完成");
    b.disabled=true;
    const current=active;
    try {
      const saved=await api("notes",{id:note?.id,revision:note?.revision,prompt:prompt.value,asset,parent,art:visuals.request()});
      if (current===active) {
        setNote(saved);
        $("#noteBar span").textContent="草稿已保存";
        window.history.replaceState(null,"","/create?note="+saved.id);
      }
    } catch(error){warn(error);}
    finally { b.disabled=false; }
  };
  let asset = null,
    active = null, parent = null;
  $("#new").onclick = () => {
    clearTimeout(timer);
    setNote(null);
    window.history.replaceState(null,"","/create?new=1");
    active = parent = null;
    file.disabled = $("#clear").disabled = false;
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
  function restoreArt(doc,original=null) {
    uploadRun++;
    asset = original;
    file.value = "";
    $("#textAsset").textContent = asset ? "沿用已上传素材" : "";
    $(".upload span").textContent = "上传图片、MP4 或 TXT";
    visuals.restore(doc);
  }
  file.onchange = async () => {
    const data = file.files[0];
    if (!data) return;
    const run = ++uploadRun, use = $("#useAs").value;
    $("#generate").disabled = true;
    $(".upload span").textContent = "正在读取素材…";
    try {
      if (data.size > 5242880) throw Error("素材不能超过 5 MB");
      const item = await api("assets",data);
      if (run !== uploadRun) return;
      if (item.kind==="text") {
        asset = item.id;
        $("#textAsset").textContent = "创意补充 · "+data.name;
        $("#clear").hidden = false;
      } else {
        visuals.set(use==="auto" ? (item.kind==="video" ? "background" : "actor") : use,item);
      }
    } catch (e) {
      warn(e);
    } finally {
      if (run===uploadRun) {
        file.value = "";
        $(".upload span").textContent = "上传图片、MP4 或 TXT";
        $("#generate").disabled = false;
      }
    }
  };
  $("#clear").onclick = () => {
    restoreArt(null);
    $("#generate").disabled = false;
  };
  $("#ideas").onclick = (e) => {
    const i = e.target.dataset.idea;
    if (i !== undefined)
      prompt.value = [
        "《星际反弹》太空打砖块，45 秒获得 8 分，3 条命。",
        "《枫林长蛇》贪吃蛇，穿越枫谷，40 秒获得 8 分。",
        "《蓝海之心》海底自由挑战，有环绕障碍和磁铁，40 秒获得 10 分。",
        "《晨光咖啡》经营一家咖啡店，采豆、萃取、做拿铁，按订单交付赚金币并升级设备。60 秒完成 6 单，分 3 阶段，后期订单加奖励。",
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
    if (changed) {
      setNote(null);
      $("#viewer").innerHTML = "";
      window.history.replaceState(null,"","/create?task="+tid);
    }
    const t = await api("tasks/" + tid);
    if (active !== tid) return;
    const done = t.state === "succeeded", failed = t.state === "failed";
    const last = t.conversation.at(-1);
    parent = done ? t.id : last.parent;
    $("#generate").disabled = !done && !failed;
    file.disabled = !done && !failed;
    $("#clear").disabled = !done && !failed;
    $("#generate").textContent = done ? "生成修改版" : failed ? "重新生成" : "正在生成…";
    $("#topic").textContent = parent ? "继续修改作品" : "想做一个什么游戏？";
    if (load || done || failed) {
      prompt.placeholder = !parent ? "描述玩法、主题和目标" :
        t.workflow?.requirements.mode === "模拟经营" ? "例如改成 75 秒，其他保持不变" :
        "比如改成 45 秒，每 6 秒获得护盾，其他保持不变";
      prompt.value = done ? "" : t.prompt;
      restoreArt(t.art,t.asset);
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
      ${t.workflow ? planSummary(t.workflow) : `<div class="steps">${steps.map((s,k)=>`<span class="${done || k<i ? "ok" : k===i ? "now" : ""}">${s}</span>`).join("")}</div>`}`;
    $("#logs").innerHTML = artReport(t.art) + qualityReport(t.evaluation) +
      `<h4>生成记录 · ${t.mode === "local" ? "本地规则 · 无模型费用" : t.mode==="studio" ? "工作台 · 无模型费用" : "模型"}</h4>${meter}` +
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
        `<div class="stage"></div><div class="row release"><a class="btn outline" href="/play/${tid}">独立预览</a><a class="studioLink" href="/studio/${tid}">参数与版本</a><div class="spacer"></div>${t.published ? '<a href="/">已发布 · 返回首页</a>' : '<button class="primary" id="publish" disabled>发布到首页</button>'}</div>`;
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
      const t = await api("tasks", { prompt: prompt.value, asset, parent, art:visuals.request() });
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
  if (query.has("note")) {
    const draft=await api("notes/"+encodeURIComponent(query.get("note")));
    if (draft.parent) await watch(draft.parent,true);
    prompt.value=draft.prompt;
    restoreArt(draft.art,draft.asset);
    setNote(draft);
    window.history.replaceState(null,"","/create?note="+draft.id);
  } else if (query.has("task")) await watch(encodeURIComponent(query.get("task")),true);
  else if (query.has("new")) $("#new").click();
  else if (tasks.length) await watch(tasks[0].id, true);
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
function bindRemix(g) {
  if ($("#remixGame")) $("#remixGame").onclick = async e=>{
    if (!me.user) {location.href="/login?back="+encodeURIComponent(url);return;}
    const b=e.currentTarget;
    b.disabled=true;
    try {
      const copy=await api("studio/"+g.id+"/versions",{kind:"remix"});
      location.href="/studio/"+copy.id;
    } catch(error){warn(error);b.disabled=false;}
  };
}
async function play() {
  const g = await api("games/" + id);
  main.innerHTML = `<div class="play"><a href="/" class="back">${icon("left")}返回首页</a>
 <div class="stage"></div><div class="row"><h2>${esc(g.title)}</h2><div class="spacer"></div>
 <button class="outline" id="restart">重新开始</button><button class="outline" id="full">${icon("expand")} 全屏</button></div>
 <p><a class="creatorLink" href="/profile/${g.owner}">${esc(g.author)}</a> · ${esc(g.tags)} · ${g.plays} 次游玩</p><p>${esc(g.description)}</p>
 <div class="row release">${g.published ? `<a class="btn outline small" href="/game/${g.id}">游戏详情与评论</a>` : ""}${g.remixable ? '<button class="primary small" id="remixGame">Remix 此游戏</button>' : ""}
 ${g.owner===me.user?.id ? `<a class="studioLink" href="/studio/${g.id}">管理版本</a>` : ""}
 ${g.origin ? `<span>Remix 自 ${esc(g.origin.author)} 的 ${g.origin.id ? `<a class="studioLink" href="/play/${g.origin.id}">${esc(g.origin.title)}</a>` : esc(g.origin.title)}</span>` : ""}</div>
 <a class="source" href="${esc(me.origin + "/" + g.manifest)}" target="_blank" rel="noreferrer">查看远端游戏清单 ↗</a></div>`;
  const box = $(".stage");
  bindRemix(g);
  $("#restart").onclick = () => mount(id, box);
  $("#full").onclick = () => box.requestFullscreen().catch(warn);
  mount(id, box, () => api("games/" + id + "/play", {}).catch(warn));
}
boot().catch((e) => {
  main.innerHTML = `<h2>${esc(e.message)}</h2><a href="/">返回首页</a>`;
});

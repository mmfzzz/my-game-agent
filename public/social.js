// Public community routes. The server selects which data is visible to this viewer.
export async function openCommunity(ctx) {
  const {api,main,esc,art,icon,warn,id,route,me,date,bindDiscussion,bindRemix} = ctx;
  const $ = selector => main.querySelector(selector);
  const query = new URLSearchParams(location.search);
  const back = "/login?back="+encodeURIComponent(location.pathname);
  const labels = ["落日","深海","星光","青芽","莓果","冰川"];
  const avatar = n => `<span class="portrait palette${n}" aria-hidden="true">
    <svg viewBox="0 0 16 16" shape-rendering="crispEdges">
      <path fill="currentColor" d="M3 3h2v2h6V3h2v3h1v2h1v4h-2v2h-2v-2H5v2H3v-2H1V8h1V6h1Z"/>
      <path fill="white" d="M4 7h2v2H4zm6 0h2v2h-2zM7 10h2v1H7z"/>
    </svg></span>`;
  const stats = g => `<span class="row numbers"><span>${icon("play")}${g.plays}</span><span>${icon("heart")}${g.likes}</span><span>${icon("chat")}${g.comments}</span></span>`;
  const creator = p => `<a class="row identity creatorLink" href="/profile/${p.id}">${avatar(p.avatar)}<div><b>${esc(p.name)}</b><p><span data-fans>${p.fans}</span> 粉丝</p></div></a>`;
  const followButton = p => me.user?.id===p.id ? "" :
    `<button class="small" id="follow" aria-pressed="${p.followed}">${p.followed?"已关注":"＋ 关注"}</button>`;
  function bindFollow(p) {
    if (!$("#follow")) return;
    $("#follow").onclick = async e=>{
      if (!me.user) {location.href=back;return;}
      const b = e.currentTarget;
      b.disabled = true;
      try {
        const data = await api("creators/"+p.id+"/follow",{enabled:!p.followed});
        p.followed = data.followed;
        b.setAttribute("aria-pressed",String(p.followed));
        b.textContent = p.followed ? "已关注" : "＋ 关注";
        $("[data-fans]").textContent = data.fans;
        if (query.get("tab")==="fans" && route==="profile") location.reload();
      } catch (err) { warn(err); }
      finally { b.disabled = false; }
    };
  }

  const shareButton = `<button id="copyLink" class="small outline">${icon("share")}分享</button>`;
  function bindShare() {
    $("#copyLink").onclick = async ()=>{
      const link = location.origin + location.pathname;
      try {
        await navigator.clipboard.writeText(link);
        warn("已复制链接，接收者需要能访问当前站点");
      } catch {
        window.prompt("请复制此链接",link);
      }
    };
  }
  const tile = g => `<a href="/game/${g.id}" class="tile work">
    <div class="thumb">${art(g)}<span>${esc(g.tags.split(",")[0])}</span></div>
    <div class="info"><h3>${esc(g.title)}</h3><p>${esc(g.author)} · ${date(g.published)}</p>${stats(g)}</div></a>`;
  const pagination = '<button id="nextPage" class="outline small" hidden>加载更多</button>';
  function list(data, path, row, empty) {
    const next = $("#nextPage"), box = $("#entries");
    function append(result) {
      box.insertAdjacentHTML("beforeend",result.items.map(row).join(""));
      if (!box.childElementCount) box.innerHTML=`<div class="emptyFeed">${empty}</div>`;
      next.hidden = result.next===null;
      next.onclick = async ()=>{
        next.disabled = true;
        try { append(await api(path+"&offset="+result.next)); }
        catch(err) { warn(err); }
        finally { next.disabled=false; }
      };
    }
    append(data);
  }

  function editProfile(p) {
    const modal = $("#editProfile");
    modal.innerHTML = `<form>
      <div class="row"><h2>编辑个人资料</h2><div class="spacer"></div><button type="button" class="close" aria-label="关闭">${icon("close")}</button></div>
      <fieldset><legend>头像</legend><div class="row">${labels.map((name,i)=>`<label>
        <input type="radio" name="avatar" aria-label="${name}" value="${i}" ${p.avatar===i?"checked":""}>${avatar(i)}</label>`).join("")}</div></fieldset>
      <label>昵称<input required name="name" maxlength="16" value="${esc(p.name)}"></label>
      <label>个人简介<textarea name="bio" maxlength="160" placeholder="介绍一下你喜欢的游戏和玩法…">${esc(p.bio)}</textarea></label>
      <p>这些资料、关注关系和已发布作品对所有访客可见。</p>
      <p role="alert"></p><button class="primary" type="submit">保存资料</button>
    </form>`;
    $("#edit").onclick = ()=>modal.showModal();
    $(".close").onclick = ()=>modal.close();
    $("form").onsubmit = async event=>{
      event.preventDefault();
      const form = event.currentTarget, data = Object.fromEntries(new FormData(form));
      const b = form.querySelector("[type=submit]");
      b.disabled = true;
      try {
        await api("profile",{...data,avatar:Number(data.avatar)});
        location.reload();
      } catch(err) { form.querySelector("[role=alert]").textContent=err.message; b.disabled=false; }
    };
  }
  async function profile() {
    const tab = query.get("tab") || "works";
    const path = "creators/"+id+"?tab="+encodeURIComponent(tab);
    const data = await api(path), p = data.creator;
    const mine = me.user?.id===p.id;
    document.title = p.name+" 的主页 · PixelPort";
    const tabs = [["works","作品",p.works],...(mine?[["feed","关注动态"]]:[]),["following","关注",p.following],["fans","粉丝",p.fans]];
    const people = ["following","fans"].includes(tab);
    main.innerHTML = `<section class="social">
      <div class="panel profileTop">
        <div class="profileCover">${art({cover:p.avatar})}</div>
        <div class="profileBody">
          <div class="row">${avatar(p.avatar)}<div class="spacer"></div>${shareButton}
            ${mine?'<button class="primary small" id="edit">编辑资料</button>':followButton(p)}</div>
          <h1>${esc(p.name)}</h1>
          <p class="bio">${esc(p.bio || (mine?"在编辑资料里写下你的游戏故事。":"这位创作者还没有填写简介。"))}</p>
          <div class="row profileStats"><span><b>${p.likes}</b> 获赞</span><span><b>${p.plays}</b> 次游玩</span>
            ${mine?'<a href="/studio">进入工作台 →</a>':""}</div>
        </div>
      </div>
      <div class="row socialTabs">${tabs.map(([key,label,n])=>`<a href="?tab=${key}" ${key===tab?'aria-current="page"':""}>${label}${n==null?"":` <span ${key==="fans"?"data-fans":""}>${n}</span>`}</a>`).join("")}</div>
      <div class="grid" id="entries"></div>${pagination}
      ${mine?'<dialog id="editProfile"></dialog>':""}
    </section>`;
    if (mine) editProfile(p);
    else bindFollow(p);
    bindShare();
    const empty = {works:mine?'还没有公开作品。<a href="/create">去创作 →</a>':"还没有公开作品。",
      feed:'关注的作者还没有新作品。<a href="/rankings">去排行榜发现更多作者 →</a>',fans:"还没有粉丝。",following:"还没有关注其他作者。"};
    list(data,path,people ? person=>`<article class="panel person">${creator(person)}<p class="bio">${esc(person.bio)}</p></article>` : tile,empty[tab]);
  }

  async function rankings() {
    const sort = query.get("sort") || "hot", mode = query.get("mode") || "";
    const path = "rankings?sort="+encodeURIComponent(sort)+"&mode="+encodeURIComponent(mode);
    const data = await api(path);
    const boards = {
      hot:["热门榜","热度 = 游玩次数 + 点赞数 × 3 + 参与评论的人数 × 2","热度"],
      new:["新作榜","按最近发布时间排列，优先展示新发布的游戏。","发布于"],
      likes:["点赞榜","按获赞数排列，获赞相同时新发布的游戏优先。","获赞"],
    };
    const [title,rule,metric] = boards[sort];
    document.title = title+" · PixelPort";
    const url = (key,filter)=>"?sort="+key+"&mode="+encodeURIComponent(filter);
    main.innerHTML = `<section class="social charts">
      <div class="row chartTitle">
        <svg viewBox="0 0 24 24" width="44" height="44" aria-hidden="true" shape-rendering="crispEdges">
          <path fill="#e46a29" d="M2 4h5v2H4v3h4v3H4v-2H2zm15 0h5v6h-2v2h-4V9h4V6h-3zM9 13h6v5h2v2H7v-2h2z"/>
          <path fill="#ffba31" d="M6 2h12v10h-2v2h-2v2h-4v-2H8v-2H6Z"/>
          <path fill="#fff5bb" d="M8 4h2v6H8Z"/><path fill="#342838" d="M6 20h12v2H6Z"/>
        </svg><h1>游戏排行榜</h1>
      </div>
      <div class="row chartTools"><div class="row socialTabs">${Object.entries(boards).map(([key,[label]])=>
        `<a href="${url(key,mode)}" ${sort===key?'aria-current="page"':""}>${label}</a>`).join("")}</div>
        <select aria-label="筛选玩法" class="outline small"><option value="">全部玩法</option>${data.modes.map(m=>`<option ${m===mode?"selected":""}>${esc(m)}</option>`).join("")}</select></div>
      <p class="rule">${rule}</p><div class="panel" id="entries"></div>${pagination}
    </section>`;
    $("select").onchange = e=>{location.href=url(sort,e.target.value);};
    list(data,path,g=>`<article class="standing">
      <b class="place" data-place="${g.position}">${String(g.position).padStart(2,"0")}</b>
      <a class="rankCover" href="/game/${g.id}" aria-label="${esc(g.title)}详情">${art(g)}</a>
      <div class="rankInfo"><a class="rankTitle" href="/game/${g.id}">${esc(g.title)}</a>
        <div><a href="/profile/${g.owner}" class="creatorLink">${esc(g.author)}</a> · ${esc(g.tags.split(",")[0])}</div></div>
      ${stats(g)}
      <div class="metric"><b>${sort==="hot"?g.heat:sort==="new"?date(g.published):g.likes}</b>${metric}</div>
      <a class="btn small outline quickPlay" href="/play/${g.id}" aria-label="游玩${esc(g.title)}">${icon("play")}<span>游玩</span></a>
    </article>`,"这个玩法还没有已发布的作品。");
  }

  async function detail() {
    const g = await api("games/"+id+"/detail");
    document.title = g.title+" · PixelPort";
    main.innerHTML = `<section class="social">
      <div class="row crumb"><a href="/">发现游戏</a>${icon("right")}游戏详情</div>
      <section class="panel detailTop">
        <div class="detailArt">${art(g)}</div>
        <div class="detailBody">
          <div class="row">${g.tags.split(",").map(tag=>`<small>${esc(tag)}</small>`).join("")}<time>${date(g.published)} 发布</time></div>
          <h1>${esc(g.title)}</h1>
          <p>${g.plays} 次游玩 · <span id="detailLikes">${g.likes}</span> 人点赞</p>
          <div class="row creatorBar">${creator(g.creator)}${followButton(g.creator)}</div>
          <div class="row gameButtons"><a class="btn primary" href="/play/${g.id}">${icon("play")}立即游玩</a>
          ${g.remixable?'<button class="outline" id="remixGame">Remix</button>':""}</div>
          <div class="row reactions"><button class="small" id="like"></button><button class="small" id="save"></button>${shareButton}</div>
        </div>
      </section>
      <div class="detailGrid"><div>
        <section class="panel guide"><h3>玩法指南</h3>
          ${g.goal?`<p><b>目标</b>${esc(g.goal)}</p><p><b>操作</b>${esc(g.controls)}</p>`:`<p>${esc(g.description)}</p>`}
          ${g.origin?`<p>Remix 自 ${esc(g.origin.author)} 的 <a href="/game/${g.origin.id}">${esc(g.origin.title)}</a></p>`:""}
        </section>
        <section class="panel discussionInline">
          <div class="row discussionHead"><h3>玩家讨论</h3><p id="commentCount"></p></div>
          <div id="composer"></div>
          <div class="thread"><div id="messages"></div><button id="more" hidden>加载更多</button></div>
        </section>
      </div><aside class="panel suggestions"><h3>你可能还喜欢</h3>
        ${g.related.map(r=>`<a href="/game/${r.id}" class="row"><div class="rankCover">${art(r)}</div><div><b>${esc(r.title)}</b><p>${esc(r.tags.split(",")[0])} · ${r.plays} 次游玩</p></div></a>`).join("")||"<p>还没有其他游戏</p>"}
      </aside></div>
    </section>`;
    bindShare();
    bindFollow(g.creator);
    bindRemix(g);
    bindDiscussion(null,()=>back)(g);
    for (const [kind,key,label] of [["like","liked","点赞"],["save","saved","收藏"]]) {
      const b = $("#"+kind);
      function paint() {
        b.setAttribute("aria-pressed",String(g[key]));
        b.innerHTML = icon(kind==="like"?"heart":"save")+(g[key]?"已":"")+label;
      }
      paint();
      b.onclick = async ()=>{
        if (!me.user) {location.href=back;return;}
        b.disabled=true;
        try {
          const result=await api("games/"+g.id+"/reaction",{kind,enabled:!g[key]});
          g[key]=result.enabled;
          if (kind==="like") $("#detailLikes").textContent=result.likes;
          paint();
        } catch(err) { warn(err); }
        finally { b.disabled=false; }
      };
    }
  }

  window.addEventListener("pageshow",event=>{ if (event.persisted) location.reload(); });
  if (route==="rankings") return rankings();
  if (!/^[a-zA-Z0-9-]+$/.test(id || "")) throw Error("无效的社区链接");
  if (route==="profile") return profile();
  return detail();
}

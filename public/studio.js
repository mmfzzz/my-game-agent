// All data on this route is scoped to the current creator.
const labels = {create:"创意生成",edit:"参数调整",restore:"历史恢复",remix:"Remix"};
const fields = {title:"标题",scene:"场景",seconds:"时限（秒）",target:"目标数量",lives:"生命值",speed:"速度倍率",color:"主题色",wave:"波浪轨迹"};
const state = r => r.published ? "已发布" : ({pending:"排队中",running:"生成中",failed:"未通过",succeeded:"草稿"})[r.state];
const stamp = time => new Date(time).toLocaleString("zh-CN",{month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit"});
const link = (path,text) => `<a class="btn outline small" href="${path}">${text}</a>`;
const badge = r => `<span class="tag ${r.published?"live":r.state}">${state(r)}</span>`;
const back = '<a class="back" href="/studio">← 全部作品</a>';

export async function openStudio({api,main,esc,art,icon,mount,warn,id}) {
  const $ = selector => main.querySelector(selector);
  main.classList.add("workspace");
  async function act(button,fn) {
    if (button.disabled) return;
    button.disabled=true;
    try { await fn(); } catch(e) { warn(e); }
    finally { button.disabled=false; }
  }
  async function library() {
    const {projects,notes} = await api("studio");
    const active = projects.filter(r=>!r.archived);
    const filtered = (key,live)=>active.filter(r=>r[key+"_id"]).map(r=>({
      ...r,id:r[key+"_id"],title:r[key+"_title"],cover:r[key+"_cover"],created:r[key+"_time"],
      state:"succeeded",published:live,
    })).sort((a,b)=>b.created-a.created);
    const tabs = [
      ["全部作品",active],["草稿",filtered("draft",false)],["已发布",filtered("release",true)],
      ["Remix",active.filter(r=>r.remix)],["已归档",projects.filter(r=>r.archived)],["创意草稿",notes],
    ];
    let current = location.hash==="#notes" ? 5 : location.hash==="#archive" ? 4 : 0;
    main.innerHTML = `<div class="studioTitle"><div><h1>创作工作台</h1>
      <p>${active.length} 个作品 · ${active.reduce((n,r)=>n+r.live,0)} 个已发布版本 · ${active.reduce((n,r)=>n+r.visits,0)} 次游玩</p></div>
      <a class="btn primary" href="/create?new=1">${icon("plus")} 新建作品</a></div>
      <div class="projectTools"><div id="projectTabs" role="group" aria-label="作品筛选">
      ${tabs.map(([name,rows],i)=>`<button data-tab="${i}">${name} <span>${rows.length}</span></button>`).join("")}</div>
      <label class="search">${icon("search")}<input type="search" placeholder="搜索标题或创意" aria-label="搜索我的作品"></label></div>
      <div id="projectGrid"></div>`;
    function render() {
      const term = $(".search input").value.trim().toLowerCase();
      main.querySelectorAll("[data-tab]").forEach(b=>b.setAttribute("aria-pressed",Number(b.dataset.tab)===current));
      const data = tabs[current][1].filter(r=>(r.title||r.prompt).toLowerCase().includes(term));
      $("#projectGrid").innerHTML = data.map(r=>current===5 ?
        `<article class="panel noteCard"><span class="tag">创意草稿</span><p>${esc(r.prompt)}</p><time>${stamp(r.updated)}</time>
        <div class="row">${link("/create?note="+r.id,"继续编辑")}<button class="plain" data-delete="${r.id}">删除</button></div></article>` :
        `<a class="panel projectCard" href="/studio/${r.id}">
        <div class="projectCover">${art(r)}<div>${badge(r)}${r.remix?'<span class="tag">Remix</span>':""}</div></div>
        <div class="projectInfo"><h3>${esc(r.title)}</h3><div>${r.total} 个版本 · ${r.live} 个已发布 · ${r.visits} 次游玩</div>
        <div class="row"><time>更新于 ${stamp(r.created)}</time><span class="spacer"></span>${icon("arrow")}</div></div></a>`).join("") ||
        `<div class="panel blank"><h3>${term?"没有匹配的内容":"这里还没有"+tabs[current][0].replace("全部","")}</h3>
          ${link("/create?new=1","开始创作")}</div>`;
    }
    $("#projectTabs").onclick = e=>{
      const b = e.target.closest("button");
      if (!b) return;
      current=Number(b.dataset.tab);
      history.replaceState(null,"",current===5?"#notes":current===4?"#archive":"/studio");
      render();
    };
    $(".search input").oninput=render;
    $("#projectGrid").onclick = e=>{
      const b = e.target.closest("[data-delete]");
      if (!b || !confirm("删除这份创意草稿？已生成的作品会保留。")) return;
      const r=notes.find(row=>row.id===b.dataset.delete);
      act(b,async()=>{
        await api("notes/"+r.id+"/delete",{revision:r.revision});
        notes.splice(notes.indexOf(r),1);
        $('[data-tab="5"] span').textContent = notes.length;
        render();
      });
    };
    render();
    if (projects.some(r=>r.busy)) {
      const timer=setInterval(async()=>{
        if (!document.hasFocus() || $(".search input").value) return;
        clearInterval(timer);
        try { await library(); } catch(e){ warn(e); }
      },2500);
    }
  }
  function editor(spec,worlds) {
    const s=spec;
    const choice = (key,options)=>`<label>${fields[key]}<select name="${key}">${options.map(([k,v])=>
        `<option value="${k}" ${k===s[key]?"selected":""}>${v}</option>`).join("")}</select></label>`;
    const number = (key,min,max,step=1)=>`<label>${fields[key]}<input required type="number" name="${key}" step="${step}" min="${min}" max="${max}" value="${s[key]}"></label>`;
    return `<form id="properties" class="panel workspacePad"><h3>参数编辑</h3>
      <p>保留原有规则和素材，保存后自动试玩。不会调用模型。</p>
      <div class="paramGrid"><label class="wide">标题<input name="title" required maxlength="24" value="${esc(s.title)}"></label>
      ${choice("scene",worlds.map((name,i)=>[i,name]))}${number("seconds",10,120)}
      ${["jump","dodge"].includes(s.rule)?"":number("target",1,30)}
      ${s.rule==="workshop"?"":number("lives",1,5)+number("speed",.6,1.6,"any")+choice("color",[["","默认"],...[..."红橙黄绿青蓝紫粉"].map(c=>[c,c])])}
      ${["catch","hunt","arena","dodge"].includes(s.rule)?`<label class="waveToggle"><input type="checkbox" name="wave" ${s.wave?"checked":""}>波浪轨迹</label>`:""}
      </div><p id="paramHelp">时间 10 至 120 秒，目标数量须与时限匹配。</p>
      <button id="saveVersion" class="primary">保存为新版本</button></form>`;
  }
  function formatSpec(doc) {
    const s=doc.spec;
    const result = {玩法:doc.mode};
    for (const key of Object.keys(fields)) {
      const v=s[key];
      result[fields[key]] = key==="scene"?doc.worlds[v]:typeof v==="boolean"?(v?"开启":"关闭"):v===""?"默认":String(v);
    }
    result["阶段"]=(s.phases||[]).map(p=>p.title+" × "+p.pace+" / +"+p.extra).join("、")||"单阶段";
    result["机制说明"]=s.program.hint;
    if (s.program.rules) {
      const events={start:"开局",second:"计时",collect:"收集",hurt:"受伤",jump:"跳跃",bounce:"反弹"};
      const effects={shield:"护盾",heal:"回血",bonus:"加分",slow:"减速",magnet:"磁铁",burst:"清屏",
        star:"星星",danger:"障碍",orbit:"环绕障碍",chaser:"追踪障碍"};
      const when={always:"",lastLife:"剩一条命",healthy:"生命充足",unprotected:"无护盾",halfTime:"下半场"};
      result["规则明细"]=s.program.rules.map(r=>[
        events[r.on]+" × "+r.every,when[r.when],r.after?r.after+" 秒后":"",r.minScore?r.minScore+" 分后":"",
        effects[r.do]+" × "+r.value].filter(Boolean).join(" · ")).join("；");
    } else {
      result["配方与收益"]=s.program.actions.map(a=>[a.label,
        ...a.delta.map((n,i)=>n?s.program.resources[i]+(n>0?"+":"")+n:""),
        a.reward?"收益 "+a.reward:"",a.upgrade?"升级成本 "+a.upgrade:""].filter(Boolean).join(" · ")).join("；");
    }
    result["角色与背景"]=Object.entries(doc.media).map(([k,v])=>k+" · "+v.slice(0,12)).join(" / ")||"内置";
    return result;
  }
  async function detail() {
    const base = "studio/"+id;
    const doc = await api(base);
    const list = doc.versions;
    const cur = list.find(x=>x.id===id);
    const numbers = new Map(list.map(v=>[v.id,v.number]));
    const busy = ["pending","running"].includes(cur.state);
    const others = list.filter(x=>x.id!==id && x.state==="succeeded").reverse();
    const compareTo = others.find(v=>v.id===cur.parent)||others[0];
    const compare = doc.spec && compareTo ? `<section id="compare" class="panel workspacePad">
      <div class="row"><h3>版本对比</h3><div class="spacer"></div>
      <select aria-label="对比版本" id="compareTo">${others.map(v=>`<option value="${v.id}" ${v.id===compareTo.id?"selected":""}>V${v.number}</option>`).join("")}</select>
      → V${cur.number}</div><div id="differences"></div></section>`:"";
    main.innerHTML=`${back}<div class="studioTitle">
      <div><h1>${esc(cur.title||cur.prompt)}</h1><p>V${cur.number} · ${esc(doc.mode||doc.step)} · ${stamp(cur.created)} ${badge(cur)}</p>
      ${doc.origin?`<p>Remix 自 ${esc(doc.origin.author)} 的《${esc(doc.origin.title)}》</p>`:""}</div>
      <div class="row">${link("/create?task="+id,doc.spec?"继续创作":"查看生成记录")}
      <button class="outline small" id="archive">${doc.archived?"移出归档":"归档作品"}</button></div></div>
      <div class="workGrid"><div class="workColumn">
      ${doc.spec?`<section class="panel workspacePad">
       <div class="stage"></div><div class="row release">
       ${link("/play/"+id,"独立预览")}
       <button class="outline small" id="restore">恢复此版</button>
       <button class="outline small" id="fork">Remix</button>
       <span class="spacer"></span><button id="release" class="${cur.published?"outline":"primary"} small">${cur.published?"取消发布":"发布此版"}</button></div>
       <label class="shareToggle"><input id="share" type="checkbox" ${cur.sharing?"checked":""}> 发布后允许其他人 Remix 此版本的玩法和游戏内素材</label>
       <p>${cur.plays} 次游玩 · ${cur.likes} 次点赞 · ${cur.comments} 条评论 · 构建 #${doc.build}</p></section>`:
       `<section class="panel workspacePad" role="status"><h3>${busy?"正在生成新版本":"此版本未通过验收"}</h3><p>${esc(doc.error||doc.step)}</p>
        ${cur.parent?link("/studio/"+cur.parent,"回到来源版本"):""}</section>`}
      ${compare}</div><div class="workColumn">
      <section class="panel workspacePad"><h3>版本历史 · ${list.length}</h3>
      <div id="revisionList">${[...list].reverse().map(v=>`<a href="/studio/${v.id}" ${v.id===id?'aria-current="page"':""}>
        <div class="row"><b>V${v.number}</b><strong>${labels[v.kind]}</strong>${v.parent?" · 来自 V"+numbers.get(v.parent):""}<span class="spacer"></span>${badge(v)}</div>
        <span>${esc(v.prompt)}</span><time>${stamp(v.created)}</time></a>`).join("")}</div></section>
      ${doc.spec?editor(doc.spec,doc.worlds):""}</div></div>`;
    async function setting(action,value) {
      await api(base+"/settings",{action,value});
      location.href=action==="archive"?"/studio"+(value?"#archive":""):"/studio/"+id;
    }
    $("#archive").onclick=e=>act(e.currentTarget,async()=>{
      if (doc.archived || confirm("归档后作品会移到已归档，已发布版本仍可游玩。")) await setting("archive",!doc.archived);
    });
    if (busy) {
      setTimeout(()=>detail().catch(warn),1100);
      return;
    }
    if (!doc.spec) return;
    const selected = $('#revisionList [aria-current]');
    if (selected) $("#revisionList").scrollTop=selected.offsetTop;
    mount(id,$(".stage"));
    async function version(kind,changes={}) {
      const task=await api(base+"/versions",{kind,changes,build:doc.build});
      location.href="/studio/"+task.id;
    }
    $("#restore").onclick=e=>act(e.currentTarget,async()=>{
      if (confirm("从 V"+cur.number+" 恢复出一份新草稿？已有版本和发布状态都会保留。")) await version("restore");
    });
    $("#fork").onclick=e=>act(e.currentTarget,()=>version("remix"));
    $("#release").onclick=e=>act(e.currentTarget,async()=>{
      if (cur.published && !confirm("取消发布后，这一版将从首页移除，保留历史互动。")) return;
      await setting("publish",!cur.published);
    });
    $("#share").onchange=async e=>{
      const toggle=e.target;
      toggle.disabled=true;
      try { await api(base+"/settings",{action:"share",value:toggle.checked}); }
      catch(error){toggle.checked=!toggle.checked;warn(error);}
      finally {toggle.disabled=false;}
    };
    const params=$("#properties").elements;
    function limits() {
      const max=Math.min(30,Math.floor(Number(params.seconds.value)*.67));
      if (params.target) params.target.max=max;
      $("#paramHelp").textContent="时限 10 至 120 秒"+(params.target?"，当前最多 "+max+" 个目标":"")+
        (params.speed?"，速度 0.6 至 1.6 倍":"")+"。";
    }
    params.seconds.oninput=limits;
    limits();
    $("#properties").onsubmit=e=>{
      e.preventDefault();
      const form=e.target;
      const changes={};
      for (const input of form.elements) {
        if (!input.name) continue;
        const original=doc.spec[input.name];
        const value=typeof original==="boolean"?input.checked:typeof original==="number"?Number(input.value):input.value.trim();
        if (original!==value) changes[input.name]=value;
      }
      act($("#saveVersion"),()=>version("edit",changes));
    };
    if (compare) {
      const diff = async()=>{
        const otherId=$("#compareTo").value;
        const other=await api("studio/"+otherId);
        if ($("#compareTo").value!==otherId) return;
        const from=formatSpec(other), to=formatSpec(doc);
        const keys=Object.keys(to).filter(k=>from[k]!==to[k]);
        $("#differences").innerHTML=keys.length?`<p>${keys.length} 项变化</p>
          <table><thead><tr><th>参数</th><th>V${numbers.get(otherId)}</th><th>V${cur.number}</th></tr></thead>
          <tbody>${keys.map(k=>`<tr><th>${k}</th><td>${esc(from[k])}</td><td>${esc(to[k])}</td></tr>`).join("")}</tbody></table>`:"<p>玩法参数、规则和美术素材一致。</p>";
      };
      $("#compareTo").onchange=()=>diff().catch(warn);
      await diff();
    }
  }
  if (id) await detail();
  else await library();
}

// Trusted QA driver, evaluated by Playwright only. Never copied to a game bundle.
// Simulated time advances the game's own update functions. All actions use inputs.
(requirements) => {
  const shop = level.rule === "workshop";
  const startButton = document.querySelector("section button");
  const key = (code, down=true) => window.dispatchEvent(new KeyboardEvent(
    down ? "keydown" : "keyup", { code, bubbles:true, cancelable:true }));
  const runs = [];
  const errors = [];
  const effects = requirements.filter(r => r.every).map(r => ({...r, expected:0, observed:0}));
  if (!shop && effects.length) {
    // Observe the compiled handlers without modifying game state or injecting events.
    const applyEffect = effect, handle = respond;
    const fired = [];
    effect = (op, value) => {
      applyEffect(op, value);
      if ((op==="shield" && inv<value) || (op==="magnet" && magnet<value) || (op==="slow" && slow<value))
        throw Error("机制持续时间异常");
      fired.push({op, value});
    };
    respond = (event, count) => {
      fired.length = 0;
      handle(event, count);
      for (const r of effects) {
        if (r.event!==event || count%r.every) continue;
        r.expected++;
        if (fired.some(f => f.op===r.op && (!r.value || f.value===r.value))) r.observed++;
      }
    };
  }
  let inputs = 0;
  function arrows(horizontal, vertical=0) {
    const axes = {ArrowRight:horizontal>0, ArrowLeft:horizontal<0,
      ArrowUp:vertical<0, ArrowDown:vertical>0};
    for (const [code, held] of Object.entries(axes)) {
      if (keys.has(code) !== held) { key(code,held); inputs++; }
    }
  }
  function toward(dx) { return Math.abs(dx)<4 ? 0 : Math.sign(dx); }
  function guideSnake() {
    if (t+1/60 < stepAt) return;
    const moves = [[1,0,"Right"],[-1,0,"Left"],[0,-1,"Up"],[0,1,"Down"]];
    const options = [];
    for (const [dx,dy,code] of moves) {
      if (dx*direction[0]+dy*direction[1] === -1) continue;
      const nx = 20+(x-20+dx*20+700)%700, ny=80+(y-80+dy*20+300)%300;
      const dist = (a,b,m) => Math.min(Math.abs(a-b),m-Math.abs(a-b));
      const occupied = body.slice(0,-1).some(([a,b]) => a===nx && b===ny);
      options.push([dist(nx,food[0],700)+dist(ny,food[1],300)+(occupied?2000:0), code]);
    }
    const code = "Arrow"+options.sort((a,b)=>a[0]-b[0])[0][1];
    key(code); key(code,false); inputs++;
  }
  function guideArcade(skill) {
    if (snake) return guideSnake();
    if (jump) {
      const obstacle = items.filter(o=>o.x>x-20).sort((a,b)=>a.x-b.x)[0];
      if (obstacle && !jumps && (obstacle.x-x)/(obstacle.v*1.42*(slow>0?.55:1)) < (skill===1?.27:.38)) {
        key("Space"); key("Space",false); inputs++;
      }
    } else if (paddle) {
      // Offset the paddle to keep the ball away from a previously cleared column.
      const aim = ball.dx>0 ? 32 : -32;
      arrows(toward(ball.x-x+(skill===2 ? aim : -aim)));
    } else if (grab) {
      const o = items.filter(o=>o.y<=y+14).sort((a,b)=>b.y-a.y)[0];
      arrows(o ? toward(o.cx-x) : 0);
    } else if (hunt || arena) {
      const distance = o => Math.hypot(x-o.cx,y-o.y);
      const o = items.filter(o=>o.good).sort((a,b)=>distance(a)-distance(b))[0];
      if (!o) return arrows(0);
      let dx=o.cx-x, dy=o.y-y;
      if (skill===2 && inv<=0) {
        const hazard = items.find(h=>!h.good && distance(h)<65);
        if (hazard) { dx+=1.8*(y-hazard.y); dy-=1.8*(x-hazard.cx); }
      }
      arrows(toward(dx),toward(dy));
    } else {
      const risks = items.filter(o=>o.y<y+35 && o.y>y-(skill===2?155:90));
      let best = -Infinity, goal=x;
      for (let cx=25;cx<=695;cx+=10) {
        let value = -Math.abs(cx-x)*.25 - Math.abs(cx-360)*.008;
        for (const o of risks) {
          const future = o.x + (wave ? 32*Math.sin((o.age+Math.max(0,y-o.y)/o.v)*3+o.phase) : 0);
          value -= Math.max(0,67-Math.abs(future-cx))*(1+o.y/180);
        }
        if (value>best) {best=value; goal=cx;}
      }
      arrows(Math.abs(goal-x)<8 ? 0 : Math.sign(goal-x));
    }
  }
  function guideShop() {
    // Work backwards from the current order until a missing ingredient can be made.
    let index = state.order;
    for (let depth=0;depth<=resources.length;depth++) {
      const need = actions[index].delta.findIndex((n,i)=>state.stock[i]+n<0);
      if (need<0) {
        if (buttons[index].disabled) throw Error("可用配方的按钮被禁用");
        buttons[index].click();
        inputs++;
        return;
      }
      index = actions.findIndex(a=>a.delta[need]>0);
      if (index<0) break;
    }
    throw Error("订单缺少可达的生产路径");
  }
  for (const skill of [0,1,2]) {
    startButton.click();
    inputs=0;
    const initial = shop ? running && !state.sales && !state.coins && state.stock.every(n=>!n) :
      playing && !t && hp===level.lives && counts.start===1;
    if (!initial) throw Error("重新开始没有恢复初始状态");
    const hz = shop ? 10 : 60;
    for (let step=0;step<(level.seconds+1)*hz && (shop?running:playing);step++) {
      if (shop) {
        if (skill && step%(skill===1 ? 8 : 3)===0) guideShop();
        advance(1/hz);
      } else {
        if (skill && (snake || step%(skill===1?9:3)===0)) guideArcade(skill);
        tick(1/hz);
        if (step%120===0) draw();
        if (![t,x,y,hp,score].every(Number.isFinite) || hp<0 || score<0) throw Error("游戏状态数值异常");
      }
    }
    const time = shop ? elapsed : t;
    const points = shop ? state.sales : scored ? score : Math.floor(time);
    const expected = shop ? state.sales>=level.target :
      hp>0 && (scored ? score>=level.target : time>=level.seconds);
    const heading = document.querySelector("h1").textContent;
    const win = heading === (shop ? "营业目标达成" : "挑战成功！");
    if ((shop?running:playing) || document.querySelector("section").hidden) errors.push("到时未结算");
    if (win!==expected || (!win && heading !== (shop?"打烊啦":"再试一次"))) errors.push("胜负判定与目标不一致");
    if (!win && time<level.seconds && (shop || hp>0)) errors.push("未到失败条件提前结束");
    runs.push({policy:["idle","normal","expert"][skill], win, seconds:+time.toFixed(2),
      points, lives:shop?null:hp, inputs, outcome:heading});
  }
  const wins = runs.slice(1).filter(r=>r.win).length;
  const difficulty = !wins ? "未能通关" : runs[0].win ? "无需操作也能获胜" :
    wins===1 ? "偏难" : "可通关";
  for (const r of effects) {
    if (r.expected!==r.observed) errors.push(r.name+"实际触发次数不符合要求");
  }
  return {runs, wins, difficulty, errors, effects, restart:true};
}

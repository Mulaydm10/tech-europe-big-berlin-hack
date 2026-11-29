// FixFlow live agent map. One persistent SVG (never re-rendered); pulses move along paths with rAF + transform only.
(function(){
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const N={
  guest:[90,300,"Guest","chat · voice · video","ph-user"],
  vision:[285,120,"Vision","camera frames","ph-eye"],
  concierge:[300,300,"Concierge","talks & fixes","ph-chat-circle-text"],
  web:[285,480,"Web search","Tavily","ph-globe-hemisphere-west"],
  diag:[510,150,"Diagnosis","hypothesis → test","ph-stethoscope"],
  decision:[525,300,"Decision engine","gates · triggers · score","ph-git-fork"],
  dispatcher:[745,300,"Dispatcher","routing loop","ph-path"],
  world:[745,110,"Outside world","calls · mail · devices","ph-broadcast"],
  watcher:[745,490,"Watcher","SLA · shifts · conflicts","ph-timer"],
};
const TEAMS=["guest_comm","property_management","technician","cleaning","guest_experience","central_ops","finops"];
const TL={guest_comm:"Guest Comms",property_management:"Property Mgmt",technician:"Technicians",cleaning:"Cleaning",guest_experience:"Guest Experience",central_ops:"Central Ops",finops:"FinOps"};
TEAMS.forEach((t,i)=>N["t_"+t]=[985,66+i*78,TL[t],"idle","ph-users-three"]);
const E=[["guest","concierge"],["guest","vision"],["vision","concierge"],["concierge","web"],["concierge","diag"],["diag","decision"],
  ["concierge","decision"],["decision","dispatcher"],["world","dispatcher"],["world","concierge"],...TEAMS.flatMap(t=>[["dispatcher","t_"+t],["watcher","t_"+t]])];
const eid=(a,b)=>`e_${a}_${b}`;
const curve=(a,b)=>{const[x1,y1]=N[a],[x2,y2]=N[b];const mx=(x1+x2)/2;return `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`;};
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
let root=null, seen=0, log=[], lastGuest={}, queue=[], dots=[];

function build(){
  root=document.createElement("section"); root.className="flow-shell";
  root.innerHTML=`<div class="flow-core">
    <div class="flow-head"><span class="eyebrow">Live agent map</span><span class="flow-legend"><i class="lg lg-a"></i>agent <i class="lg lg-t"></i>team busy</span><span id="liveChip" class="live-chip idle"><span class="lc-dot"></span><span id="lcText">All agents idle</span></span><span id="flowNow" class="flow-now"></span></div>
    <div class="flow-grid"><div class="flow-canvas"><svg viewBox="0 0 1080 560" class="flow-svg" aria-label="Live map of AI agents and teams">
      <g>${E.map(([a,b])=>`<path id="${eid(a,b)}" d="${curve(a,b)}" class="edge"/>`).join("")}</g>
      <g id="dots"></g>
      <g>${Object.entries(N).map(([k,[x,y,l,sub]])=>{const team=k.startsWith("t_");const w=156,h=team?52:60;
        return `<g id="n_${k}" class="node ${team?"team":"agent"}" transform="translate(${x-w/2},${y-h/2})">
          <rect class="ring" width="${w}" height="${h}" rx="14"/><rect class="box" width="${w}" height="${h}" rx="14"/>
          <rect class="spin" x="-3" y="-3" width="${w+6}" height="${h+6}" rx="17" pathLength="100"/>
          <foreignObject x="10" y="${h/2-14}" width="28" height="28"><div class="ic"><i class="ph ${N[k][4]}"></i></div></foreignObject>
          <text x="46" y="${team?23:26}" class="nl">${esc(l)}</text><text x="46" y="${team?39:43}" class="ns">${esc(sub)}</text></g>`}).join("")}</g>
    </svg></div>
    <aside class="flow-log"><div class="eyebrow">What's happening</div><ol id="flowLog"><li class="muted">Waiting for activity. Start a situation or write as a guest.</li></ol></aside></div></div>`;
  requestAnimationFrame(tick);
}
function pulse(a,b){
  let p=document.getElementById(eid(a,b)), rev=false; if(!p){ p=document.getElementById(eid(b,a)); rev=true; } if(!p) return;
  p.classList.add("hot"); clearTimeout(p._t); p._t=setTimeout(()=>p.classList.remove("hot"),900);
  ping(b);
  if(reduce) return;
  const NS="http://www.w3.org/2000/svg", g=document.createElementNS(NS,"g"); g.setAttribute("class","dot");
  g.innerHTML=`<circle r="9" class="dot-halo"/><circle r="3.6" class="dot-core"/>`; document.getElementById("dots").appendChild(g);
  dots.push({g,p,len:p.getTotalLength(),rev,t0:performance.now(),dur:900});
}
function ping(k){ const n=document.getElementById("n_"+k); if(!n) return; n.classList.remove("ping"); void n.getBoundingClientRect(); n.classList.add("ping"); }
const ease=t=>1-Math.pow(1-t,3);
let LIVE=null, liveAt=0;
const AGENT_NODE={concierge:"concierge",dispatcher:"dispatcher",vision:"vision"};
const PHASE={thinking:"thinking",tool:"running"};
const TOOLNAME={reply_to_guest:"writing to the guest",show_guide:"sending a video guide",ask_to_see:"asking for the camera",hold_flat:"holding a replacement flat",call_guest:"calling the guest (Vonage)",open_case:"opening a case",web_search:"searching the web (Tavily)",
  update_diagnosis:"updating the diagnosis",hand_off_to_dispatch:"handing off → Dispatcher",plan_routing:"planning the routing",create_ticket:"creating a ticket",update_ticket:"updating a ticket",
  resolve_case:"resolving the case",change_checkout:"checking checkout policy",done:"wrapping up"};
function liveText(L,sec){ const who={concierge:"Concierge",dispatcher:"Dispatcher",vision:"Vision"}[L.agent]||L.agent;
  const what=L.phase==="thinking"?`thinking · ${L.detail||""}`:(TOOLNAME[L.detail]||L.detail);
  return `${who} — ${what} · ${sec.toFixed(1)}s${L.model?` · ${L.model}`:""}`; }
function tick(now){
  if(LIVE){ const sec=Math.max(0,(Date.now()/1000-LIVE.since)); const t=document.getElementById("lcText"); if(t) t.textContent=liveText(LIVE,sec);
    const k=AGENT_NODE[LIVE.agent]; const ns=k&&document.querySelector(`#n_${k} .ns`); if(ns) ns.textContent=(LIVE.phase==="thinking"?"thinking ":"")+sec.toFixed(1)+"s"; }
  dots=dots.filter(d=>{ const t=Math.min(1,(now-d.t0)/d.dur), e=ease(t), L=(d.rev?1-e:e)*d.len, pt=d.p.getPointAtLength(L);
    d.g.setAttribute("transform",`translate(${pt.x},${pt.y})`); d.g.style.opacity=t<.85?1:(1-t)/.15; if(t>=1){ d.g.remove(); return false;} return true; });
  if(queue.length && (!queue._next || now>=queue._next)){ const job=queue.shift(); job(); queue._next=now+420; }
  requestAnimationFrame(tick);
}
function hops(a,S){ const t=a.tool, i=a.input||{}, r=a.result||{};
  const team=i.team||(r.ticket_id&&S.tickets[r.ticket_id]?S.tickets[r.ticket_id].team:null);
  if(a.agent==="vision") return [["guest","vision"],["vision","concierge"]];
  if(a.agent==="phone") return [["concierge","guest"]];
  if(a.agent==="worker"){ const tk=S.tickets[(a.input||{}).ticket]; const t=tk?tk.team:"technician";
    return a.tool==="committed"?[["t_"+t,"dispatcher"],["dispatcher","t_guest_comm"]]:[["watcher","t_"+t]]; }
  if(a.agent==="call") return a.tool==="haru_said"||a.tool==="gradium_said"?[["concierge","guest"]]:[["guest","concierge"]];
  if(a.agent==="logistics"){ const tk=S.tickets[(a.input||{}).ticket]; const t=tk?tk.team:"property_management";
    return a.tool==="merge"?[["t_"+t,"dispatcher"],["concierge","guest"]]:[["dispatcher","t_"+t]]; }
  if(a.agent==="openjev") return a.tool==="dispatch"?[["decision","dispatcher"],["dispatcher","t_"+((a.input||{}).team||"guest_comm")]]:[["concierge","decision"]];
  if(a.agent==="human") return [["t_guest_comm","dispatcher"],["concierge","guest"]];
  if(a.agent==="world") return [["world",Object.values(S.cases).some(c=>c.reservation_id===a.rid&&c.status==="escalated")?"dispatcher":"concierge"]];
  if(a.agent==="watcher"){ const ids=String(i.actions||"").match(/T-\d+/g)||[];
    let teams=[...new Set(ids.map(x=>S.tickets[x]&&S.tickets[x].team).filter(Boolean))];
    if(a.tool==="conflict_scan") teams=["central_ops","guest_comm"];
    return teams.map(t=>["watcher","t_"+t]); }
  if(a.agent==="concierge"){ if(["reply_to_guest","show_guide","ask_to_see"].includes(t)) return [["concierge","guest"]];
    if(t==="web_search") return [["concierge","web"],["web","concierge"]]; if(t==="update_diagnosis") return [["concierge","diag"],["diag","decision"]];
    if(t==="hand_off_to_dispatch") return [["concierge","decision"],["decision","dispatcher"]]; return [["guest","concierge"]]; }
  if(a.agent==="dispatcher"){ if(team) return [["dispatcher","t_"+team]]; return [["decision","dispatcher"]]; }
  return []; }
// The Watcher re-reports the same conflict on every tick, so its actions string arrives as the
// same sentence twenty times over. One line per distinct finding, with a count.
function tidy(raw){
  const parts = String(raw||"").split(/,\s*/).map(x=>x.trim()).filter(Boolean);
  if (!parts.length) return "";
  const seen = new Map();
  for (const part of parts) seen.set(part, (seen.get(part)||0) + 1);
  const rows = [...seen].slice(0,3).map(([text,n]) => esc(text) + (n>1 ? ` <em>&times;${n}</em>` : ""));
  const rest = seen.size - rows.length;
  return rows.join(", ") + (rest>0 ? ` <em>and ${rest} more</em>` : "");
}
function say(a){ const i=a.input||{}, r=a.result||{};
  const who={concierge:["ph-chat-circle-text","Concierge"],dispatcher:["ph-path","Dispatcher"],vision:["ph-eye","Vision"],human:["ph-headset","Colleague"],phone:["ph-phone","Phone line"],logistics:["ph-phone-call","Logistics"],worker:["ph-wrench","Ticket worker"],call:["ph-phone","Call"],openjev:["ph-git-fork","OpenJev"],watcher:["ph-timer","Watcher"],world:["ph-broadcast","Outside world"]}[a.agent]||["ph-dot","?"];
  const what={reply_to_guest:"replied to the guest",show_guide:"sent a video guide",ask_to_see:"asked to see it on camera",open_case:"opened a case",web_search:`searched “${esc((i.query||"").slice(0,46))}”`,
    update_diagnosis:"updated the diagnosis",hand_off_to_dispatch:"handed off to dispatch",plan_routing:"planned the routing",create_ticket:`opened a ticket for ${esc(TL[i.team]||i.team||"")}`,
    update_ticket:"updated a ticket",resolve_case:"resolved the case",change_checkout:"moved the checkout",look:"looked at the camera",done:"finished routing",
    tick:tidy(i.actions)||"follow-up",hold_flat:`held a flat for relocation`,joined_call:"joined the live call; AI paused",call_answered:"call answered by the guest",call_completed:"call ended",call_failed:"call failed",call_busy:"guest's line was busy",call_unanswered:"call not answered",call_guest:"is calling the guest",video_invite:"sent a video-call link by SMS",call_owner:`called ${esc((i.person||"").split(" ")[0])} to work the ticket`,committed:`${esc((i.person||"").split(" ")[0])} committed${r.eta?" for "+esc(r.eta):""}${r.needs_approval?" (needs approval)":""}`,started:`started (${esc(i.channel||"call")})`,ended:"ended",haru_said:`Mia (Haru) said “${esc((i.text||"").slice(0,60))}”`,gradium_said:`agents said (Gradium) “${esc((i.text||"").slice(0,60))}”`,brief_call:`called ${esc((i.person||"").split(" ")[0])} to brief them`,merge:`merged ${esc((i.person||"").split(" ")[0])} into the guest's call`,classify:`classified the case as ${esc((i.openjev||""))}`,dispatch:`routed to ${esc(TL[i.team]||i.team||"")} in one step`,conflict_scan:tidy(i.actions)||"conflict scan"}[a.tool]||esc(a.tool.replace(/_/g," "));
  const dur=a.ms!=null?`<span class="dur">${(a.ms/1000).toFixed(1)}s</span>`:"";
  return `<i class="ph ${who[0]}"></i><span class="flex-1"><b>${who[1]}</b> ${what}${r.linked_to_existing?" <em>(linked)</em>":""}${r.error?' <em class="err">tool error</em>':""}</span>${dur}`; }
function pushLog(html){ log.unshift(html); log=log.slice(0,40); const ol=document.getElementById("flowLog"); if(!ol) return;
  const li=document.createElement("li"); li.className="new"; li.innerHTML=html; if(ol.firstElementChild&&ol.firstElementChild.classList.contains("muted")) ol.innerHTML=""; ol.prepend(li); while(ol.children.length>40) ol.lastChild.remove(); }

let focus="";
function applyFocus(){ if(!root) return; TEAMS.forEach(t=>{ const on=!focus||focus===t;
  document.getElementById("n_t_"+t)?.classList.toggle("dim",!on); document.getElementById("n_t_"+t)?.classList.toggle("focus",!!focus&&focus===t);
  ["dispatcher","watcher"].forEach(s=>document.getElementById(eid(s,"t_"+t))?.classList.toggle("dim",!on)); }); }
window.FlowViz={
  focusTeam(t){ focus=t||""; applyFocus(); },
  mount(el){ if(!root) build(); if(root.parentNode!==el) el.appendChild(root); applyFocus(); },
  update(S){ if(!root) build();
    const prev=LIVE; LIVE=S.live||null; const chip=document.getElementById("liveChip");
    if(chip){ chip.classList.toggle("idle",!LIVE); if(!LIVE){ const t=document.getElementById("lcText"); if(t) t.textContent="All agents idle"; } }
    Object.keys(AGENT_NODE).forEach(k=>{ const g=document.getElementById("n_"+AGENT_NODE[k]); if(!g) return; const on=LIVE&&LIVE.agent===k; g.classList.toggle("active",!!on);
      if(!on){ const ns=g.querySelector(".ns"); if(ns) ns.textContent=N[AGENT_NODE[k]][3]; } });
    if(LIVE&&(!prev||prev.agent!==LIVE.agent)) { const k=AGENT_NODE[LIVE.agent]; if(k) ping(k); }
    const nw=document.getElementById("flowNow"); if(nw) nw.textContent=new Date(S.now).toLocaleString([], {weekday:"short",hour:"2-digit",minute:"2-digit"});
    TEAMS.forEach(t=>{ const g=document.getElementById("n_t_"+t); if(!g) return; const open=Object.values(S.tickets).filter(x=>x.team===t&&x.status!=="done");
      g.querySelector(".ns").textContent=open.length?`${open.length} open · ${[...new Set(open.map(x=>(x.assignee||"").split(" ")[0]))].join(", ")}`:"idle"; g.classList.toggle("busy",open.length>0); });
    for(const [rid,ms] of Object.entries(S.messages||{})){ const n=ms.filter(m=>m.from==="guest"&&m.tag!=="history").length;
      if(lastGuest[rid]!==undefined&&n>lastGuest[rid]) queue.push(()=>{ pulse("guest","concierge"); pushLog(`<i class="ph ph-user"></i><span><b>${esc((S.reservations[rid]||{}).guest_name||"Guest")}</b> wrote</span>`); }); lastGuest[rid]=n; }
    const acts=S.activity||[]; if(acts.length<seen) { seen=0; log=[]; }
    acts.slice(seen).forEach(a=>queue.push(()=>{ hops(a,S).forEach(([x,y],j)=>setTimeout(()=>pulse(x,y),j*300)); pushLog(say(a)); })); seen=acts.length;
  },
};
})();

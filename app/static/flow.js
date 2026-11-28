// FixFlow live agent map + decision flowchart. Persistent SVG so pulses survive dashboard re-renders.
(function(){
const N={ // node: [x,y,label,sub,color]
  guest:[90,300,"Guest","chat · voice · video","#34d399"],
  vision:[270,120,"Vision agent","Gemini · camera frames","#818cf8"],
  concierge:[300,300,"Concierge","Gemini · talks & fixes","#34d399"],
  web:[270,480,"Web search","Tavily","#38bdf8"],
  diag:[500,150,"Diagnosis loop","hypotheses → test → update","#a78bfa"],
  decision:[520,300,"Decision engine","2 gates · triggers · score","#fbbf24"],
  dispatcher:[740,300,"Dispatcher","Gemini · routing loop","#f59e0b"],
  world:[740,110,"Outside world","calls · emails · devices","#94a3b8"],
  watcher:[740,490,"Watcher","SLA · shifts · conflicts","#fb7185"],
};
const TEAMS=["guest_comm","property_management","technician","cleaning","guest_experience","central_ops","finops"];
TEAMS.forEach((t,i)=>N["t_"+t]=[975,70+i*76,t,"","#64748b"]);
const E=[["guest","concierge"],["guest","vision"],["vision","concierge"],["concierge","web"],["concierge","diag"],["diag","decision"],
  ["concierge","decision"],["decision","dispatcher"],["world","dispatcher"],["world","concierge"],...TEAMS.flatMap(t=>[["dispatcher","t_"+t],["watcher","t_"+t]])];
const id=(a,b)=>`e_${a}_${b}`;
function curve(a,b){const[x1,y1]=N[a],[x2,y2]=N[b];const mx=(x1+x2)/2;return `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`;}
let svg=null, seen=0, lastV=-1, log=[];
function build(){
  const s=document.createElement("div"); s.id="flowRoot";
  s.innerHTML=`<div class="flow-shell"><div class="flow-core">
   <div class="flow-head"><span class="eyebrow">Live agent map</span><span id="flowNow" class="flow-now"></span></div>
   <div class="flow-grid"><svg viewBox="0 0 1060 560" class="flow-svg">
    <defs><radialGradient id="glow"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset=".4" stop-color="#6ee7b7" stop-opacity=".6"/><stop offset="1" stop-color="#6ee7b7" stop-opacity="0"/></radialGradient>
    <filter id="blur"><feGaussianBlur stdDeviation="6"/></filter></defs>
    <g>${E.map(([a,b])=>`<path id="${id(a,b)}" d="${curve(a,b)}" class="edge"/>`).join("")}</g>
    <g>${Object.entries(N).map(([k,[x,y,l,sub,c]])=>{const team=k.startsWith("t_");const w=team?150:150,h=team?50:58;
      return `<g id="n_${k}" class="node" transform="translate(${x-w/2},${y-h/2})"><rect class="halo" width="${w}" height="${h}" rx="16" style="--c:${c}"/>
      <rect class="box" width="${w}" height="${h}" rx="16"/><circle cx="16" cy="${h/2}" r="4.5" fill="${c}"/>
      <text x="30" y="${team?21:24}" class="nl">${team?"":l}</text><text x="30" y="${team?37:42}" class="ns">${sub}</text></g>`}).join("")}</g>
    <g id="pulses"></g></svg>
    <div class="flow-log"><div class="eyebrow">What's happening</div><ol id="flowLog"></ol></div></div></div></div>`;
  return s;
}
function pulse(a,b,color){ const p=document.getElementById(id(a,b))||document.getElementById(id(b,a)); if(!p) return;
  const rev=!document.getElementById(id(a,b)); const g=document.getElementById("pulses");
  const NS="http://www.w3.org/2000/svg"; const c=document.createElementNS(NS,"circle"); c.setAttribute("r","7"); c.setAttribute("fill",color||"url(#glow)");
  c.setAttribute("filter","url(#blur)"); const c2=document.createElementNS(NS,"circle"); c2.setAttribute("r","3"); c2.setAttribute("fill","#fff");
  [c,c2].forEach(el=>{const m=document.createElementNS(NS,"animateMotion"); m.setAttribute("dur","1.1s"); m.setAttribute("fill","freeze");
    m.setAttribute("keyPoints",rev?"1;0":"0;1"); m.setAttribute("keyTimes","0;1"); m.setAttribute("calcMode","spline"); m.setAttribute("keySplines",".32 .72 0 1");
    const mp=document.createElementNS(NS,"mpath"); mp.setAttribute("href","#"+p.id); m.appendChild(mp); el.appendChild(m); g.appendChild(el); m.beginElement(); setTimeout(()=>el.remove(),1300);});
  p.classList.add("hot"); setTimeout(()=>p.classList.remove("hot"),1400); flash(b);
}
function flash(k){ const n=document.getElementById("n_"+k); if(!n) return; n.classList.remove("ping"); void n.getBBox(); n.classList.add("ping"); }
function route(a){ // activity -> list of hops
  const t=a.tool, inp=a.input||{}, res=a.result||{};
  const team=inp.team||(res.ticket_id&&window.S&&S.tickets[res.ticket_id]?S.tickets[res.ticket_id].team:null);
  if(a.agent==="vision") return [["guest","vision"],["vision","concierge"]];
  if(a.agent==="world") return [["world",a.rid&&S.cases&&Object.values(S.cases).some(c=>c.reservation_id===a.rid&&c.status==="escalated")?"dispatcher":"concierge"]];
  if(a.agent==="watcher") return TEAMS.slice(0,3).map(x=>["watcher","t_"+x]);
  if(a.agent==="concierge"){ if(["reply_to_guest","show_guide","ask_to_see"].includes(t)) return [["concierge","guest"]];
    if(t==="web_search") return [["concierge","web"],["web","concierge"]]; if(t==="update_diagnosis") return [["concierge","diag"],["diag","decision"]];
    if(t==="hand_off_to_dispatch") return [["concierge","decision"],["decision","dispatcher"]]; return [["guest","concierge"]]; }
  if(a.agent==="dispatcher"){ if(t==="web_search") return [["dispatcher","decision"]]; if(team) return [["dispatcher","t_"+team]]; return [["decision","dispatcher"]]; }
  return [];
}
function label(a){ const i=a.input||{}, r=a.result||{}; const who={concierge:"💬 Concierge",dispatcher:"🧭 Dispatcher",vision:"👁 Vision",watcher:"⏱ Watcher",world:"🌐 World"}[a.agent]||a.agent;
  const what={reply_to_guest:"replied to guest",show_guide:"sent a video guide",ask_to_see:"asked to see it on camera",open_case:"opened a case",web_search:`searched “${(i.query||"").slice(0,48)}”`,
    update_diagnosis:"updated diagnosis",hand_off_to_dispatch:"handed off to dispatch",plan_routing:"planned routing",create_ticket:`ticket → ${i.team||""}`,
    update_ticket:"updated a ticket",resolve_case:"resolved the case",change_checkout:"moved checkout",look:"looked at camera",done:"finished routing",tick:i.actions||"follow-up",conflict_scan:i.actions||"conflict scan"}[a.tool]||a.tool.replace(/_/g," ");
  return `<b>${who}</b> ${esc2(what)}${r.linked_to_existing?" (linked)":""}${r.error?' <span class="err">error</span>':""}`; }
const esc2=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
let lastGuest={};
window.FlowViz={
  mount(el){ if(!svg) svg=build(); el.appendChild(svg); },
  update(S){ window.S=S; if(!svg) svg=build(); const now=document.getElementById("flowNow"); if(now) now.textContent=new Date(S.now).toLocaleString([], {weekday:"short",hour:"2-digit",minute:"2-digit"});
    // team labels with live owners
    TEAMS.forEach(t=>{ const n=document.querySelector(`#n_t_${t} .nl`); const s=document.querySelector(`#n_t_${t} .ns`); if(!n||!S.teams[t]) return;
      const open=Object.values(S.tickets).filter(x=>x.team===t&&x.status!=="done"); n.textContent={guest_comm:"Guest Comms",property_management:"Property Mgmt",technician:"Technicians",cleaning:"Cleaning",guest_experience:"Guest Experience",central_ops:"Central Ops",finops:"FinOps"}[t]||S.teams[t].label;
      s.textContent=open.length?`${open.length} open · ${[...new Set(open.map(x=>x.assignee.split(" ")[0]))].join(", ")}`:"idle";
      document.getElementById("n_t_"+t).classList.toggle("busy",open.length>0); });
    // new guest messages -> pulse guest->concierge
    for(const [rid,ms] of Object.entries(S.messages||{})){ const g=ms.filter(m=>m.from==="guest"&&m.tag!=="history").length; if(lastGuest[rid]!==undefined&&g>lastGuest[rid]){ pulse("guest","concierge"); log.unshift(`<b>🙋 ${esc2((S.reservations[rid]||{}).guest_name||"Guest")}</b> wrote`);} lastGuest[rid]=g; }
    const acts=S.activity||[]; if(acts.length<seen) seen=0;
    const fresh=acts.slice(seen); seen=acts.length;
    fresh.forEach((a,i)=>setTimeout(()=>{ route(a).forEach(([x,y],j)=>setTimeout(()=>pulse(x,y),j*450)); log.unshift(label(a)); log=log.slice(0,40);
      const ol=document.getElementById("flowLog"); if(ol) ol.innerHTML=log.map((l,k)=>`<li class="${k===0?"new":""}">${l}</li>`).join(""); }, i*650));
    const ol=document.getElementById("flowLog"); if(ol&&!fresh.length) ol.innerHTML=log.map(l=>`<li>${l}</li>`).join("")||'<li class="muted">Waiting for activity. Start a situation or write as a guest.</li>';
  },
};
})();

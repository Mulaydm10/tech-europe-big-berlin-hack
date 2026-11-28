// Context graph view: d3 force layout of everything FixFlow retrieved around one guest.
(function(){
const COLORS={guest:"#34d399",unit:"#8fbf2f",building:"#14b8a6",property:"#0ea5e9",city:"#6366f1",notes:"#a78bfa",
  knowledge:"#c084fc",equipment:"#f59e0b",lock:"#fb923c",job:"#facc15",email:"#60a5fa",contact:"#94a3b8",
  case:"#f43f5e",diagnosis:"#e879f9",decision:"#fbbf24",ticket:"#fb7185",person:"#f97316",team:"#fdba74"};
const LABEL={guest:"Guest",unit:"Apartment",building:"Building",property:"Property",city:"City",notes:"Notes",knowledge:"Knowledge",
  equipment:"Equipment",lock:"Smart lock",job:"Cleaning/repair job",email:"Ops email",contact:"Owner/contact",case:"Case",
  diagnosis:"Diagnosis",decision:"Decision engine",ticket:"Ticket",person:"Person",team:"Team"};
let sim=null;
window.ContextGraph={
  async render(el, rid){
    const d=await (await fetch(`/api/graph/${encodeURIComponent(rid)}`)).json();
    el.innerHTML=`<div class="cg-wrap"><div class="cg-head"><span class="eyebrow">Context graph</span>
      <span class="cg-stats">${d.stats.nodes} records · ${d.stats.edges} links · <b>${d.stats.used}</b> used by the AI</span></div>
      <div class="cg-grid"><svg class="cg-svg"></svg><aside class="cg-side" id="cgSide"><div class="eyebrow">Record</div>
      <p class="cg-hint">Hover or tap a node. Glowing nodes are the ones the agents relied on for this guest.</p></aside></div>
      <div class="cg-legend">${Object.entries(LABEL).filter(([k])=>d.nodes.some(n=>n.kind===k)).map(([k,v])=>`<span><i style="background:${COLORS[k]}"></i>${v}</span>`).join("")}</div></div>`;
    const svg=d3.select(el.querySelector(".cg-svg")), W=el.querySelector(".cg-svg").clientWidth||900, H=560;
    svg.attr("viewBox",`0 0 ${W} ${H}`);
    const nodes=d.nodes.map(n=>({...n})), links=d.edges.map(e=>({...e}));
    const root=svg.append("g");
    svg.call(d3.zoom().scaleExtent([.4,3]).on("zoom",ev=>root.attr("transform",ev.transform)));
    const link=root.append("g").selectAll("line").data(links).join("line").attr("class","cg-link");
    const node=root.append("g").selectAll("g").data(nodes).join("g").attr("class",n=>"cg-node"+(n.used?" used":""))
      .call(d3.drag().on("start",(ev,n)=>{if(!ev.active)sim.alphaTarget(.3).restart();n.fx=n.x;n.fy=n.y;})
        .on("drag",(ev,n)=>{n.fx=ev.x;n.fy=ev.y;}).on("end",(ev,n)=>{if(!ev.active)sim.alphaTarget(0);n.fx=null;n.fy=null;}));
    node.append("circle").attr("class","halo").attr("r",n=>size(n)+7).attr("fill",n=>COLORS[n.kind]||"#999");
    node.append("circle").attr("r",n=>size(n)).attr("fill",n=>COLORS[n.kind]||"#999");
    node.append("text").attr("dy",n=>size(n)+12).attr("text-anchor","middle").text(n=>n.label.length>26?n.label.slice(0,25)+"…":n.label);
    const side=el.querySelector("#cgSide"), esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
    const show=n=>{ side.innerHTML=`<div class="eyebrow" style="color:${COLORS[n.kind]}">${LABEL[n.kind]||n.kind}${n.used?" · used by AI":""}</div>
      <h3>${esc(n.label)}</h3><p>${esc(n.detail)||"–"}</p>
      <div class="cg-rel">${links.filter(l=>l.source.id===n.id||l.target.id===n.id).map(l=>{const o=l.source.id===n.id?l.target:l.source;
        return `<div>${esc(l.label)} → <b>${esc(o.label)}</b></div>`}).join("")}</div>`;
      node.classed("dim",x=>x!==n&&!links.some(l=>(l.source===n&&l.target===x)||(l.target===n&&l.source===x)));
      link.classed("hot",l=>l.source===n||l.target===n); };
    node.on("mouseenter",(ev,n)=>show(n)).on("click",(ev,n)=>show(n));
    svg.on("dblclick.zoom",null).on("click",ev=>{ if(ev.target.tagName==="svg"){ node.classed("dim",false); link.classed("hot",false);} });
    if(sim) sim.stop();
    sim=d3.forceSimulation(nodes).force("link",d3.forceLink(links).id(n=>n.id).distance(l=>["knowledge","equipment","job","lock","email"].includes(l.source.kind||"")?70:95).strength(.7))
      .force("charge",d3.forceManyBody().strength(-260)).force("center",d3.forceCenter(W/2,H/2)).force("collide",d3.forceCollide(n=>size(n)+18))
      .on("tick",()=>{ link.attr("x1",l=>l.source.x).attr("y1",l=>l.source.y).attr("x2",l=>l.target.x).attr("y2",l=>l.target.y);
        node.attr("transform",n=>`translate(${n.x},${n.y})`); });
    const first=nodes.find(n=>n.kind==="case")||nodes[0]; if(first) show(first);
  }
};
function size(n){ return {guest:13,unit:12,case:12,building:10,property:10,city:10,ticket:9,diagnosis:9,decision:9}[n.kind]||7; }
})();

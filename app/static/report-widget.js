/* FixFlow guest help widget. Embed on a page served by the FixFlow origin:
   <script src="/static/report-widget.js" data-reservation-id="R-5001" defer></script> */
(() => {
  if (window.FixFlowWidget) return;
  const script = document.currentScript;
  const apiBase = (script?.dataset.apiBase || "").replace(/\/$/, "");
  let reservationId = script?.dataset.reservationId || new URLSearchParams(location.search).get("r");
  let state = null;
  let version = null;
  let open = false;
  let busy = false;
  let lastSignature = "";
  const examples = ["Das WLAN funktioniert nicht", "Die Heizung ist aus", "Ich habe kein warmes Wasser", "Ich komme nicht in die Wohnung"];

  const host = document.createElement("div");
  host.id = "fixflow-widget";
  const root = host.attachShadow({mode: "open"});
  root.innerHTML = `
    <style>
      :host{all:initial;font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#183029}
      *{box-sizing:border-box}
      .launcher{position:fixed;z-index:2147483646;right:24px;bottom:24px;border:0;border-radius:999px;background:#155b48;color:white;box-shadow:0 10px 32px #133e3280;display:flex;align-items:center;gap:10px;padding:14px 18px;cursor:pointer;font-family:inherit;font-size:14px;font-weight:700;line-height:1.2;letter-spacing:.01em;transition:transform .16s,background .16s}
      .launcher:hover{transform:translateY(-2px);background:#104b3b}.launcher:focus-visible,.close:focus-visible,.send:focus-visible,.chip:focus-visible{outline:3px solid #d7ad52;outline-offset:3px}
      .launcher svg{width:21px;height:21px;flex:none}
      .panel{position:fixed;z-index:2147483646;right:24px;bottom:88px;width:min(390px,calc(100vw - 32px));height:min(600px,calc(100dvh - 108px));background:#fff;border:1px solid #e1e8e3;border-radius:20px;box-shadow:0 20px 70px #12392b3b;display:none;overflow:hidden;flex-direction:column}
      .panel.open{display:flex;animation:appear .18s ease-out}@keyframes appear{from{opacity:0;transform:translateY(9px)}to{opacity:1;transform:none}}
      .head{background:#155b48;color:#fff;padding:20px 20px 17px;display:flex;gap:12px;align-items:start}
      .brand{width:38px;height:38px;display:grid;place-items:center;background:#ffffff25;border:1px solid #ffffff42;border-radius:12px;font-size:20px;flex:none}
      .headcopy{flex:1;min-width:0}.head h2{font-size:16px;line-height:1.2;margin:0 0 4px;font-weight:750}.head p{font-size:12px;line-height:1.35;margin:0;color:#d6eee3}
      .close{background:none;border:0;color:#fff;cursor:pointer;font-size:27px;line-height:20px;padding:2px 0 8px 8px}
      .body{flex:1;min-height:0;overflow-y:auto;background:#f7faf8;padding:18px 16px;scrollbar-color:#b9d0c5 transparent}
      .intro{padding:15px;background:#fff;border:1px solid #e3ece6;border-radius:15px;margin-bottom:16px;box-shadow:0 2px 8px #1c4d360a}
      .eyebrow{font-size:10px;font-weight:800;letter-spacing:.11em;text-transform:uppercase;color:#638275;margin-bottom:7px}
      .intro strong{display:block;font-size:15px;line-height:1.35}.intro p{font-size:12px;line-height:1.5;color:#5c6f66;margin:7px 0 0}
      .examples{display:flex;flex-wrap:wrap;gap:7px;margin-top:13px}.chip{border:1px solid #cfdfd5;background:#f5faf6;border-radius:999px;color:#235943;padding:8px 10px;cursor:pointer;font-family:inherit;font-size:11px;font-weight:600;line-height:1.2;text-align:left}.chip:hover{background:#e7f3e9}
      .messages{display:flex;flex-direction:column;gap:10px}.row{display:flex;flex-direction:column;align-items:flex-start;gap:3px}.row.guest{align-items:flex-end}.bubble{max-width:88%;border-radius:14px 14px 14px 4px;background:#fff;border:1px solid #e4ebe6;padding:10px 12px;font-size:13px;line-height:1.5;white-space:pre-wrap;overflow-wrap:anywhere}.guest .bubble{background:#ddf1e5;border-color:#d4e9da;border-radius:14px 14px 4px 14px}.meta{font-size:10px;color:#789083;padding:0 4px}
      .status{font-size:12px;color:#5e7668;min-height:16px;padding:0 16px 6px}.status.error{color:#a33e3e}
      .compose{border-top:1px solid #e2ebe5;padding:12px;background:#fff;display:flex;gap:8px}.compose input{flex:1;min-width:0;border:1px solid #cfdbd3;border-radius:12px;padding:11px 12px;background:#fff;color:#183029;font:13px inherit;outline:0}.compose input:focus{border-color:#38856b;box-shadow:0 0 0 3px #d9efe2}.send{border:0;border-radius:12px;background:#155b48;color:white;width:42px;display:grid;place-items:center;cursor:pointer}.send:disabled{opacity:.5;cursor:wait}.send svg{width:18px;height:18px}
      .foot{font-size:10px;text-align:center;color:#879b8f;padding:0 12px 9px;background:#fff}
      @media(max-width:480px){.launcher{right:16px;bottom:16px}.panel{right:8px;bottom:76px;width:calc(100vw - 16px);height:min(650px,calc(100dvh - 92px));border-radius:18px}}
      @media(prefers-reduced-motion:reduce){.panel.open{animation:none}.launcher{transition:none}}
    </style>
    <button class="launcher" type="button" aria-controls="fixflow-panel" aria-expanded="false" aria-label="Problem melden und Hilfe öffnen">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H5l-2.5 2v-6.5A7.5 7.5 0 1 1 20 11.5Z"/><path d="M8 11h8M8 14h5"/></svg>
      <span>Problem melden</span>
    </button>
    <section class="panel" id="fixflow-panel" role="dialog" aria-label="Problem melden" aria-modal="false">
      <header class="head"><div class="brand" aria-hidden="true">✳</div><div class="headcopy"><h2>Wie können wir helfen?</h2><p>Der digitale Concierge hilft sofort und leitet bei Bedarf weiter.</p></div><button class="close" type="button" aria-label="Fenster schließen">×</button></header>
      <div class="body"><div class="intro"><div class="eyebrow">Dein Aufenthalt</div><strong>Beschreibe uns dein Anliegen</strong><p>Du kannst direkt schreiben oder ein häufiges Problem auswählen.</p><div class="examples"></div></div><div class="messages" aria-live="polite"></div></div>
      <div class="status" role="status"></div>
      <form class="compose"><input type="text" maxlength="2000" autocomplete="off" aria-label="Deine Nachricht" placeholder="Was ist passiert?" required><button class="send" type="submit" aria-label="Nachricht senden"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m3 20 18-8L3 4l2 7 9 1-9 1-2 7Z"/></svg></button></form>
      <div class="foot">FixFlow · Gästeservice</div>
    </section>`;
  document.body.appendChild(host);
  const $ = selector => root.querySelector(selector);
  const panel = $(".panel"), launcher = $(".launcher"), body = $(".body"), messages = $(".messages"), status = $(".status"), input = $(".compose input"), sendButton = $(".send");
  const setStatus = (message, error = false) => { status.textContent = message; status.classList.toggle("error", error); };
  const pickReservation = () => {
    if (!state?.reservations) return;
    if (reservationId && state.reservations[reservationId]) return;
    const reservations = Object.values(state.reservations);
    const now = Date.now();
    reservationId = (reservations.find(r => Date.parse(r.check_in) <= now && now < Date.parse(r.check_out)) || reservations[0])?.id;
  };
  const render = () => {
    pickReservation();
    const conversation = state?.messages?.[reservationId] || [];
    const signature = `${reservationId}:${conversation.length}:${conversation.at(-1)?.text || ""}`;
    if (signature === lastSignature) return;
    lastSignature = signature;
    messages.replaceChildren();
    for (const message of conversation) {
      const row = document.createElement("div");
      row.className = `row ${message.from === "guest" ? "guest" : "host"}`;
      const bubble = document.createElement("div"); bubble.className = "bubble";
      bubble.textContent = String(message.text || "").replace(/\n\[CAMERA\][^\n]*/g, "");
      const meta = document.createElement("div"); meta.className = "meta";
      meta.textContent = message.from === "guest" ? "Du" : "Concierge";
      row.append(bubble, meta); messages.append(row);
    }
    body.scrollTop = body.scrollHeight;
  };
  const load = async () => {
    try {
      const response = await fetch(`${apiBase}/api/state${version == null ? "" : `?v=${version}`}`, {cache:"no-store"});
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      if (!payload.unchanged) { state = payload; version = payload.version; render(); }
      if (!reservationId) setStatus("Kein Aufenthalt gefunden.", true);
      else if (!busy) setStatus("");
    } catch { setStatus("Verbindung nicht verfügbar. Bitte versuche es erneut.", true); }
  };
  const send = async text => {
    text = text.trim(); if (!text || busy) return;
    if (!reservationId) { await load(); if (!reservationId) return; }
    busy = true; sendButton.disabled = true; setStatus("Concierge antwortet …");
    try {
      const response = await fetch(`${apiBase}/api/message`, {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({reservation_id:reservationId,text,channel:"chat"})});
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      input.value = "";
      version = null;
      await load();
    } catch { setStatus("Nachricht konnte nicht gesendet werden. Bitte erneut versuchen.", true); }
    finally { busy = false; sendButton.disabled = false; if (!status.classList.contains("error")) setStatus(""); }
  };
  for (const label of examples) {
    const chip = document.createElement("button"); chip.type = "button"; chip.className = "chip"; chip.textContent = label;
    chip.addEventListener("click", () => send(label)); $(".examples").appendChild(chip);
  }
  const setOpen = value => {
    open = value; panel.classList.toggle("open", open); launcher.setAttribute("aria-expanded", String(open));
    launcher.querySelector("span").textContent = open ? "Hilfe schließen" : "Problem melden";
    if (open) { load(); input.focus(); } else launcher.focus();
  };
  launcher.addEventListener("click", () => setOpen(!open));
  $(".close").addEventListener("click", () => setOpen(false));
  $(".compose").addEventListener("submit", event => { event.preventDefault(); send(input.value); });
  document.addEventListener("keydown", event => { if (open && event.key === "Escape") setOpen(false); });
  window.FixFlowWidget = {open:() => setOpen(true),close:() => setOpen(false),setReservation:id => {reservationId=id; lastSignature=""; render();}};
  load();
  setInterval(() => { if (open) load(); }, 3000);
})();

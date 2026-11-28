import type { Lang, Phase, Playbook, Scope, Team, Urgency } from "@/lib/types";
import { berlinHour, nightsBetween, prettyDate } from "@/lib/time";

export type CaseContext = {
  lang: Lang;
  today: string;
  guest: string;
  firstName: string;
  channel: string;
  stayStatus: string;
  checkIn: string;
  checkOut: string;
  guests: number;
  rate: number;
  total: number;
  tax: number;
  unitName: string;
  city: string;
  address: string;
  wifiSsid: string;
  wifiPassword: string;
  accessCode: string;
  accessNotes: string;
  accessNotesDe: string;
  heatingNotes: string;
  heatingNotesDe: string;
  quietHours: string;
  boiler: string;
  lastMaintenance: string;
  cleanliness: number;
  turnoverReady: boolean;
  sameDayTurnover: boolean;
  hotspot: boolean;
  text: string;
};

export type FactDraft = { label: string; value: string };

export type Plan = {
  phase: Phase;
  playbook: Playbook | null;
  team: Team;
  urgency: Urgency;
  status: "waiting_guest" | "resolved" | "open" | "in_progress";
  handledBy: "ai" | "person";
  scope: Scope;
  title: string;
  guestMessage: string;
  summary: string;
  suggestedReply: string;
  facts: FactDraft[];
  steps: string[];
  assignOwner: boolean;
};

const ESCALATE =
  /\bstill\b|\bimmer noch\b|\bdoesn'?t work\b|\bdoes not work\b|\bgeht nicht\b|\bfunktioniert nicht\b|\bdidn'?t help\b|\bhat nicht geholfen\b|\btried\b|\bprobiert\b|\balready\b|\bschon\b|\bno connection\b|\bkein internet\b|\bkein wlan\b|\bred light\b|\brote lampe\b|\bkeeps going\b|\bgeht weiter\b/i;

const DISPUTE =
  /\brefund\b|\berstattung\b|\bwrong\b|\bfalsch\b|\btoo much\b|\bzu viel\b|\btwice\b|\bdoppelt\b|\bcharged\b/i;

const LOCKOUT = /\blocked out\b|\bausgesperrt\b|\blost (?:my |the )?key\b|\bschl(?:ü|ue)ssel verloren\b/i;

const KEYPAD_DEAD =
  /\bkeypad (?:is )?(?:broken|dead)\b|\bcode (?:doesn'?t|does not|geht nicht) work\b|\btastatur\b/i;

const BAGS = /\bbags?\b|\bluggage\b|\bkoffer\b/i;

export function detectLang(text: string): Lang {
  const de = text.match(
    /\b(ich|nicht|kein|keine|bitte|wohnung|heizung|warmwasser|tür|rechnung|handtuch|schmutzig|funktioniert|wlan|und|ist|kalt|anreise|abreise|danke|hallo|geht|immer|noch)\b/gi,
  );
  const en = text.match(
    /\b(the|my|please|wifi|wi-fi|heating|water|key|invoice|towel|dirty|apartment|check|still|thanks|hello|doesn'?t|need)\b/gi,
  );
  return (de?.length ?? 0) > (en?.length ?? 0) ? "de" : "en";
}

function score(text: string, patterns: string[]) {
  let total = 0;
  for (const pattern of patterns) {
    if (new RegExp(pattern, "i").test(text)) total += 2;
  }
  return total;
}

const PRIORITY = [
  "safety",
  "hot_water",
  "early_checkin",
  "late_checkout",
  "dirty",
  "heating",
  "appliance",
  "access",
  "noise",
  "wifi",
  "supplies",
  "invoice",
];

export function classify(text: string, playbooks: Playbook[], priorIds: string[]) {
  const trimmed = text.trim();
  const lang = detectLang(trimmed);
  if (/^(hi|hello|hey|hallo|moin|guten tag|good morning|good evening|hi there)[!., ]*$/i.test(trimmed)) {
    return { phase: "greet" as Phase, playbook: null, lang, score: 0 };
  }
  const ranked = playbooks
    .map((playbook) => ({ playbook, score: score(trimmed, playbook.patterns) }))
    .filter((item) => item.score > 0)
    .sort((a, b) => {
      if (b.score !== a.score) return b.score - a.score;
      return PRIORITY.indexOf(a.playbook.id) - PRIORITY.indexOf(b.playbook.id);
    });

  if (ranked.length === 0) {
    return { phase: "clarify" as Phase, playbook: null, lang, score: 0 };
  }

  let best = ranked[0];
  const heating = ranked.find((item) => item.playbook.id === "heating");
  const water = ranked.find((item) => item.playbook.id === "hot_water");
  if (heating && water) {
    const waterish = /\bwater\b|\bshower\b|\bdusche\b|\bwarmwasser\b|\bboiler\b/i.test(trimmed);
    const heatish = /\bheat|\bheiz|\bradiat|\bthermostat|\bfreezing/i.test(trimmed);
    best = waterish && !heatish ? water : heatish && !waterish ? heating : water.score >= heating.score ? water : heating;
  }

  const playbook = best.playbook;
  const already = priorIds.includes(playbook.id);
  const escalating = ESCALATE.test(trimmed);
  let phase: Phase = "escalate";
  if (playbook.solvable === "hybrid") {
    phase = already && escalating ? "escalate" : "guide";
  } else if (playbook.solvable === "routed") {
    phase = "route";
  } else if (playbook.solvable === "ai") {
    phase = playbook.id === "wifi" && already && escalating ? "escalate" : "resolve";
  }
  return { phase, playbook, lang, score: best.score };
}

function say(lang: Lang, en: string, de: string) {
  return lang === "de" ? de : en;
}

function supplyItem(text: string, lang: Lang) {
  if (/handt|towel/i.test(text)) return say(lang, "towels", "Handtücher");
  if (/klopapier|toilet paper/i.test(text)) return say(lang, "toilet paper", "Klopapier");
  if (/shampoo/i.test(text)) return "Shampoo";
  if (/kaffee|coffee/i.test(text)) return say(lang, "coffee pods", "Kaffeepads");
  if (/pillow|kissen/i.test(text)) return say(lang, "an extra pillow", "ein zusätzliches Kissen");
  return say(lang, "what you asked for", "das, worum du gebeten hast");
}

function applianceName(text: string, lang: Lang) {
  if (/dish|spül|spuel/i.test(text)) return say(lang, "dishwasher", "Spülmaschine");
  if (/wash|wasch/i.test(text)) return say(lang, "washing machine", "Waschmaschine");
  if (/oven|backofen/i.test(text)) return say(lang, "oven", "Backofen");
  if (/fridge|kühl|kuehl/i.test(text)) return say(lang, "fridge", "Kühlschrank");
  if (/micro|mikrow/i.test(text)) return say(lang, "microwave", "Mikrowelle");
  return say(lang, "appliance", "Gerät");
}

function stayFacts(ctx: CaseContext, playbook: Playbook): FactDraft[] {
  const nights = nightsBetween(ctx.checkIn, ctx.checkOut);
  return [
    { label: "Guest", value: `${ctx.guest} · ${ctx.channel} · ${ctx.guests} guests` },
    {
      label: "Stay",
      value: `${prettyDate(ctx.checkIn)} → ${prettyDate(ctx.checkOut)} · ${nights} nights · ${ctx.stayStatus.replace("_", " ")}`,
    },
    { label: "Apartment", value: `${ctx.unitName}, ${ctx.address}, ${ctx.city}` },
    { label: "Money", value: `€${ctx.rate} a night · €${ctx.total} total · €${ctx.tax} city tax` },
    { label: "Playbook", value: `${playbook.title} · ${Math.round(playbook.confidence * 100)}% from ${playbook.timesSeen} cases` },
  ];
}

function learnedLines(playbook: Playbook, lang: Lang) {
  return playbook.learned
    .filter((item) => !item.internal)
    .map((item) => (lang === "de" ? item.textDe : item.textEn));
}

export function buildPlan(input: {
  phase: Phase;
  playbook: Playbook | null;
  ctx: CaseContext;
}): Plan {
  const { ctx } = input;
  const lang = ctx.lang;
  const playbook = input.playbook;
  const baseFacts = playbook ? stayFacts(ctx, playbook) : [];

  if (input.phase === "greet" || !playbook) {
    return {
      phase: input.phase === "greet" ? "greet" : "clarify",
      playbook: null,
      team: "guest-care",
      urgency: "low",
      status: "resolved",
      handledBy: "ai",
      scope: "reservation",
      title: "",
      guestMessage:
        input.phase === "greet"
          ? say(
              lang,
              `Hello ${ctx.firstName}. You're in ${ctx.unitName}. What do you need?`,
              `Hallo ${ctx.firstName}. Du bist in ${ctx.unitName}. Wobei brauchst du Hilfe?`,
            )
          : say(
              lang,
              "Tell me a little more. I can sort Wi-Fi, the door code, heating, hot water, cleaning, towels, checkout, or a question about the bill. If it is something else, say so and a person will take it.",
              "Schreib ein bisschen genauer. Ich kann WLAN, Türcode, Heizung, warmes Wasser, Reinigung, Handtücher, Check-out oder die Rechnung klären. Wenn es etwas anderes ist, sag es, dann übernimmt ein Mensch.",
            ),
      summary: "",
      suggestedReply: "",
      facts: [],
      steps: [],
      assignOwner: false,
    };
  }

  const tips = learnedLines(playbook, lang);
  const hour = berlinHour();
  const codeLive = ctx.checkIn < ctx.today || (ctx.checkIn === ctx.today && (hour >= 15 || ctx.stayStatus === "in_house"));
  let phase = input.phase;

  if (playbook.id === "access" && KEYPAD_DEAD.test(ctx.text)) phase = "escalate";
  if (playbook.id === "invoice" && DISPUTE.test(ctx.text) && !/\bcity tax\b|\bkurtaxe\b|\bortstaxe\b/i.test(ctx.text)) {
    phase = "escalate";
  }
  if (playbook.id === "early_checkin") {
    phase = ctx.checkIn === ctx.today && !ctx.turnoverReady ? "escalate" : "resolve";
  }
  if (playbook.id === "late_checkout") {
    phase = ctx.sameDayTurnover && BAGS.test(ctx.text) ? "escalate" : "resolve";
  }
  const plan: Plan = {
    phase,
    playbook,
    team: phase === "guide" || phase === "resolve" ? "guest-care" : playbook.team,
    urgency: playbook.urgency,
    status: "open",
    handledBy: "person",
    scope: playbook.scope,
    title: playbook.title,
    guestMessage: "",
    summary: "",
    suggestedReply: "",
    facts: baseFacts,
    steps: [...playbook.steps],
    assignOwner: false,
  };

  const dates = `${prettyDate(ctx.checkIn, lang)} – ${prettyDate(ctx.checkOut, lang)}`;

  if (playbook.id === "wifi" && phase === "resolve") {
    plan.status = "resolved";
    plan.handledBy = "ai";
    plan.title = "Wi-Fi details sent";
    plan.guestMessage = say(
      lang,
      `The network is ${ctx.wifiSsid}. The password is ${ctx.wifiPassword}. The router is in the hallway cupboard. If the light is red, hold the small reset for ten seconds, wait two minutes, and try again.`,
      `Das Netz heißt ${ctx.wifiSsid}. Das Passwort ist ${ctx.wifiPassword}. Der Router steht im Flurschrank. Wenn die Lampe rot ist, den kleinen Reset zehn Sekunden halten, zwei Minuten warten und es noch einmal versuchen.`,
    );
    plan.summary = `${ctx.guest} asked for the Wi-Fi in ${ctx.unitName}. The password was sent. No one needs to do anything unless they write again.`;
    plan.facts.push({ label: "Sent to the guest", value: `${ctx.wifiSsid} / ${ctx.wifiPassword}` });
    plan.suggestedReply = "";
  } else if (playbook.id === "wifi" && phase === "escalate") {
    plan.team = "maintenance";
    plan.urgency = "normal";
    plan.status = "open";
    plan.handledBy = "person";
    plan.scope = "unit";
    plan.title = "Wi-Fi still down";
    plan.guestMessage = ctx.hotspot
      ? say(
          lang,
          "The password is right, and it is still down, so this is the line or the router. Maintenance will look at it. There is a small hotspot in the lockbox if you need to be online before they arrive. The code you already have opens it.",
          "Das Passwort stimmt, und es geht trotzdem nicht. Dann liegt es an der Leitung oder am Router. Die Technik schaut es sich an. Im Schlüsseltresor liegt ein kleiner Hotspot, falls du vorher online musst. Derselbe Code öffnet ihn.",
        )
      : say(
          lang,
          "The password is right, and it is still down, so this is the line or the router. I'm asking maintenance to check it. There isn't a spare hotspot in this apartment.",
          "Das Passwort stimmt, und es geht trotzdem nicht. Dann liegt es an der Leitung oder am Router. Ich bitte die Technik, nachzusehen. Einen Ersatz-Hotspot gibt es in dieser Wohnung nicht.",
        );
    plan.summary = `${ctx.guest} already has the Wi-Fi details for ${ctx.unitName} and it is still dead. This is no longer a password question. Maintenance owns the router.`;
    plan.steps = [
      "Do not send the password again.",
      ctx.hotspot
        ? "A hotspot is in the lockbox. They have been told."
        : "There is no hotspot here. Do not invent one.",
      ...playbook.steps.slice(2),
    ];
    plan.suggestedReply = say(
      lang,
      `Maintenance has the router in ${ctx.unitName}. I'll write again when someone has a time.`,
      `Die Technik hat den Router in ${ctx.unitName}. Ich schreibe wieder, sobald es eine Uhrzeit gibt.`,
    );
  } else if (playbook.id === "access" && phase === "resolve") {
    plan.status = "resolved";
    plan.handledBy = "ai";
    plan.team = "guest-care";
    if (!codeLive) {
      plan.title = "Door code held";
      plan.guestMessage = say(
        lang,
        `Your code isn't active yet. It opens at 15:00 on ${prettyDate(ctx.checkIn, lang)}. It will be in this chat then, so you don't need to write again just for the code.`,
        `Dein Code ist noch nicht aktiv. Er geht am ${prettyDate(ctx.checkIn, lang)} um 15:00 Uhr auf. Er steht dann hier im Chat, du musst nicht extra noch einmal schreiben.`,
      );
      plan.summary = `${ctx.guest} asked how to get into ${ctx.unitName}. Arrival is ${prettyDate(ctx.checkIn)}, and the code stays locked until 15:00 that day. Nothing was sent.`;
      plan.facts.push({ label: "Code", value: "Withheld. Opens 15:00 on arrival day." });
    } else {
      plan.title = LOCKOUT.test(ctx.text) ? "Door code sent again" : "Door code sent";
      plan.guestMessage = say(
        lang,
        `You can go straight in. The code is ${ctx.accessCode}. ${ctx.accessNotes} If the keypad stays red, press # and then the code again.`,
        `Du kannst direkt rein. Der Code ist ${ctx.accessCode}. ${ctx.accessNotesDe} Wenn die Tastatur rot bleibt, # drücken und den Code noch einmal eingeben.`,
      );
      plan.summary = `${ctx.guest} is allowed in. The door code for ${ctx.unitName} was sent.`;
      plan.facts.push({ label: "Code sent", value: ctx.accessCode });
    }
  } else if (playbook.id === "access" && phase === "escalate") {
    plan.team = "local";
    plan.urgency = "urgent";
    plan.status = "open";
    plan.title = "Keypad needs a person";
    plan.guestMessage = say(
      lang,
      "The keypad needs someone on the ground. The local team is on the way, and you don't need to force the door. We'll write here when they are close.",
      "An der Tastatur muss jemand vor Ort schauen. Das lokale Team ist unterwegs, bitte die Tür nicht aufdrücken. Wir schreiben, wenn sie in der Nähe sind.",
    );
    plan.summary = `${ctx.guest} cannot get into ${ctx.unitName} and a new code will not fix it. Local team, urgent. Code on file is ${ctx.accessCode}, already the one they would have used.`;
    plan.steps = [
      "Do not send the code again. It is already the one on file, and the keypad is not taking it.",
      "Someone from the local team goes to the street door. Tell the guest when that person is close.",
      "Stay on the chat with them until they are inside. Do not ask them to force the door.",
    ];
    plan.facts.push({ label: "Code on file", value: ctx.accessCode });
    plan.suggestedReply = say(
      lang,
      "Someone from the local team is coming to the door. Stay where you can see the street entrance.",
      "Jemand vom lokalen Team kommt zur Tür. Bleib so, dass du den Hauseingang siehst.",
    );
  } else if (playbook.id === "early_checkin" && phase === "resolve") {
    plan.status = "resolved";
    plan.handledBy = "ai";
    if (ctx.checkIn !== ctx.today) {
      plan.title = "Early check-in not today";
      plan.guestMessage = say(
        lang,
        `Early check-in is only something we can confirm on the morning you arrive, ${prettyDate(ctx.checkIn, lang)}. Write here then. Check-in itself is 15:00.`,
        `Früher einchecken können wir erst am Morgen deiner Anreise zusagen, am ${prettyDate(ctx.checkIn, lang)}. Schreib dann hier. Der Check-in selbst ist um 15:00 Uhr.`,
      );
      plan.summary = `${ctx.guest} asked to arrive early, but the stay starts ${prettyDate(ctx.checkIn)}. No promise made.`;
    } else {
      plan.title = "Early check-in from 13:00";
      plan.guestMessage = say(
        lang,
        `You can come from 13:00 today. The apartment is ready. The door code is ${ctx.accessCode}. ${ctx.accessNotes}`,
        `Du kannst heute ab 13:00 Uhr kommen. Die Wohnung ist fertig. Der Türcode ist ${ctx.accessCode}. ${ctx.accessNotesDe}`,
      );
      plan.summary = `${ctx.unitName} is turned and empty. ${ctx.guest} may arrive from 13:00. The code was sent.`;
      plan.facts.push({ label: "Turnover", value: "Ready" });
    }
  } else if (playbook.id === "early_checkin" && phase === "escalate") {
    plan.team = "cleaning";
    plan.urgency = "high";
    plan.status = "open";
    plan.title = "Early check-in, clean still open";
    plan.guestMessage = say(
      lang,
      "The apartment isn't ready for an early arrival today. Check-in stays 15:00. Someone is checking whether it can be sooner, and we'll write here if it can.",
      "Die Wohnung ist für eine frühere Anreise heute nicht fertig. Der Check-in bleibt um 15:00 Uhr. Jemand prüft, ob es früher geht, und wir schreiben hier, falls ja.",
    );
    plan.summary = `${ctx.guest} wants to arrive before 15:00 at ${ctx.unitName}. The turnover is still open, so this is cleaning's decision. Do not promise 13:00.`;
    plan.facts.push({ label: "Turnover", value: "Not ready" }, { label: "Earliest we ever offer", value: "13:00, only if cleaning confirms" });
    plan.steps = [
      "Ask cleaning for a real time before you reply with one.",
      "If they cannot finish before 15:00, say so plainly. Offer a place to leave bags, not a discount.",
      ...playbook.steps,
    ];
    plan.suggestedReply = say(
      lang,
      "I'm checking with cleaning whether the apartment can be ready before 15:00. I won't guess a time.",
      "Ich frage die Reinigung, ob die Wohnung vor 15:00 Uhr fertig sein kann. Eine Uhrzeit rate ich nicht.",
    );
  } else if (playbook.id === "late_checkout" && phase === "resolve") {
    plan.status = "resolved";
    plan.handledBy = "ai";
    if (ctx.sameDayTurnover) {
      plan.title = "Late checkout declined";
      plan.guestMessage = say(
        lang,
        `Someone arrives the day you leave, so checkout stays 11:00 on ${prettyDate(ctx.checkOut, lang)}. If you want the bags taken at the door that morning, say so and the local team will meet you.`,
        `Am Tag deiner Abreise kommt jemand Neues, deshalb bleibt der Check-out am ${prettyDate(ctx.checkOut, lang)} um 11:00 Uhr. Wenn das lokale Team die Koffer an der Tür nehmen soll, sag Bescheid.`,
      );
      plan.summary = `${ctx.guest} asked to leave later. ${ctx.unitName} has a same-day arrival, so 11:00 stands. No charge and no exception. Bags only if they ask.`;
    } else {
      plan.title = "Late checkout until 13:00";
      plan.guestMessage = say(
        lang,
        `You can leave at 13:00 on ${prettyDate(ctx.checkOut, lang)}. Nobody arrives after you, so the extra two hours are yours. No charge.`,
        `Du kannst am ${prettyDate(ctx.checkOut, lang)} um 13:00 Uhr gehen. Nach dir kommt niemand, die zwei Stunden gehören dir. Ohne Aufpreis.`,
      );
      plan.summary = `${ctx.guest} can check out of ${ctx.unitName} at 13:00 on ${prettyDate(ctx.checkOut)}. The calendar is empty after them. Confirmed in the chat.`;
    }
    plan.facts.push({ label: "Same-day arrival", value: ctx.sameDayTurnover ? "Yes" : "No" });
  } else if (playbook.id === "late_checkout" && phase === "escalate") {
    plan.team = "local";
    plan.status = "open";
    plan.urgency = "normal";
    plan.assignOwner = true;
    plan.title = "Bag drop on checkout morning";
    plan.guestMessage = say(
      lang,
      `Checkout stays 11:00, and the local team can take the bags at the door that morning. We'll confirm who is coming closer to ${prettyDate(ctx.checkOut, lang)}.`,
      `Der Check-out bleibt um 11:00 Uhr, und das lokale Team kann die Koffer am Morgen an der Tür nehmen. Wer kommt, bestätigen wir näher am ${prettyDate(ctx.checkOut, lang)}.`,
    );
    plan.summary = `${ctx.guest} needs a bag drop at ${ctx.unitName} on ${prettyDate(ctx.checkOut)} because the apartment turns over the same day. Local team owns the handoff.`;
    plan.suggestedReply = say(
      lang,
      "Leave the bags inside the door at 11:00 and write here. We'll collect them.",
      "Stell die Koffer um 11:00 Uhr hinter die Tür und schreib hier. Wir holen sie.",
    );
  } else if (playbook.id === "supplies") {
    const item = supplyItem(ctx.text, lang);
    plan.phase = "route";
    plan.team = "local";
    plan.status = "in_progress";
    plan.handledBy = "ai";
    plan.urgency = "low";
    plan.assignOwner = true;
    plan.title = `Drop-off: ${item}`;
    plan.guestMessage = say(
      lang,
      `${item[0].toUpperCase()}${item.slice(1)} will be at the door by 18:00. You don't need to be in.`,
      `${item} liegen bis 18:00 Uhr vor der Tür. Du musst nicht da sein.`,
    );
    plan.summary = `${ctx.guest} in ${ctx.unitName} asked for ${item}. They have been told 18:00. The local team still has to walk it over. Guest care is done.`;
    plan.facts.push({ label: "Drop", value: `${item} by 18:00` });
    plan.suggestedReply = "";
  } else if (playbook.id === "hot_water") {
    plan.team = "maintenance";
    plan.urgency = "urgent";
    plan.status = "open";
    plan.scope = "building";
    plan.title = "No hot water";
    plan.guestMessage = say(
      lang,
      "The hot water in the building is out. I've asked maintenance to come today. We'll write here when someone is on the way. You don't have to wait in the apartment.",
      "Im Haus gibt es kein warmes Wasser. Die Technik ist für heute beauftragt. Wir schreiben hier, wenn jemand unterwegs ist. Du musst nicht in der Wohnung warten.",
    );
    plan.summary = `${ctx.guest} has no hot water in ${ctx.unitName}, ${ctx.address}. The boiler is shared: ${ctx.boiler}. Start with the building, not a tutorial. Do not offer a hotel until maintenance gives a time.`;
    plan.facts.push(
      { label: "Boiler", value: ctx.boiler },
      { label: "Last service", value: ctx.lastMaintenance },
      { label: "Scope", value: "Building, until a technician says otherwise" },
    );
    plan.suggestedReply = say(
      lang,
      "Maintenance is coming to the building today. If you would rather not stay in a cold shower this evening, say so and I'll ask about a heater.",
      "Die Technik kommt heute ins Haus. Wenn du heute Abend nicht kalt duschen willst, sag Bescheid, dann frage ich wegen eines Heizlüfters.",
    );
  } else if (playbook.id === "heating" && phase === "guide") {
    plan.team = "guest-care";
    plan.status = "waiting_guest";
    plan.handledBy = "ai";
    plan.urgency = "normal";
    plan.title = "Heating guide sent";
    const tipText = tips.length ? ` ${tips.join(" ")}` : "";
    plan.guestMessage = say(
      lang,
      `Here is the heating in ${ctx.unitName}. ${ctx.heatingNotes}${tipText} Try that, and tell me if it is still cold.`,
      `So ist die Heizung in ${ctx.unitName}. ${ctx.heatingNotesDe}${tipText} Probier das, und schreib mir, wenn es kalt bleibt.`,
    );
    plan.summary = `${ctx.guest} says ${ctx.unitName} is cold. The first move is the apartment note, not a technician. Waiting to hear if they tried it. Boiler: ${ctx.boiler}.`;
    plan.facts.push({ label: "Heating note", value: ctx.heatingNotes }, { label: "Learned and already told", value: tips.join(" ") || "Nothing yet" });
    plan.suggestedReply = say(
      lang,
      "If it is still cold after that, tell me and I will send someone. You don't need to take the radiator apart.",
      "Wenn es danach immer noch kalt ist, schreib mir, dann schicke ich jemanden. Den Heizkörper musst du nicht aufmachen.",
    );
  } else if (playbook.id === "heating") {
    plan.team = "maintenance";
    plan.urgency = "high";
    plan.status = "open";
    plan.title = "Heating still cold";
    plan.guestMessage = say(
      lang,
      `Thanks for trying that. I'm asking maintenance to look at the heating in ${ctx.unitName}. You don't need to stay in for it. We'll write here when someone is on the way.`,
      `Danke, dass du es probiert hast. Die Technik schaut sich die Heizung in ${ctx.unitName} an. Du musst nicht dableiben. Wir schreiben, wenn jemand unterwegs ist.`,
    );
    plan.summary = `${ctx.guest} already tried the heating guide in ${ctx.unitName} and it is still cold. Stop sending tips. Maintenance should see this apartment before anyone blames the building boiler (${ctx.boiler}).`;
    plan.steps = [
      "They already have the valve tip. Do not send it again.",
      "Visit the apartment first. The shared boiler was serviced recently, so it is the weaker guess.",
      ...playbook.steps.slice(1),
    ];
    plan.facts.push({ label: "Already tried", value: tips.join(" ") || ctx.heatingNotes }, { label: "Boiler", value: ctx.boiler });
    plan.suggestedReply = say(
      lang,
      "Maintenance has the heating. If the apartment is too cold to sleep in tonight, say so and I'll ask the local team for a heater.",
      "Die Technik hat die Heizung. Wenn du heute Nacht nicht schlafen kannst, weil es zu kalt ist, sag Bescheid. Dann frage ich das lokale Team nach einem Heizlüfter.",
    );
  } else if (playbook.id === "dirty") {
    plan.team = "cleaning";
    plan.urgency = "high";
    plan.status = "open";
    plan.title = "Not clean on arrival";
    plan.guestMessage = say(
      lang,
      "I'm sorry. That isn't how the apartment should have been. A cleaner is being sent, and a person from our team will confirm the time here. You can leave your bags and come back.",
      "Das tut mir leid. So sollte die Wohnung nicht sein. Eine Reinigung kommt, und jemand aus dem Team bestätigt dir hier die Uhrzeit. Du kannst die Taschen abstellen und wiederkommen.",
    );
    const goodwill =
      ctx.channel === "Direct"
        ? "A direct booking can be adjusted by finance."
        : `${ctx.channel} refunds go through the channel, not as cash.`;
    plan.summary = `${ctx.guest} arrived to a dirty ${ctx.unitName}. Cleanliness last stay was ${ctx.cleanliness}/5. Nightly rate €${ctx.rate}. Do not mention money yet. If it is not ready within an hour of 15:00, offer 20% of one night or a late checkout tomorrow. ${goodwill}`;
    plan.facts.push(
      { label: "Last cleanliness", value: `${ctx.cleanliness} / 5` },
      { label: "Turnover", value: ctx.turnoverReady ? "Marked ready" : "Still open" },
      { label: "Goodwill, if you need it", value: `20% of €${ctx.rate}, or a late checkout. Not in the first message.` },
      { label: "Refund path", value: goodwill },
    );
    plan.steps = [
      ctx.cleanliness < 4
        ? "Score was under 4. Book a deep clean after this stay, not only a reclean now."
        : "One reclean. Deep clean only if they find more than a missed surface.",
      ...playbook.steps,
    ];
    plan.suggestedReply = say(
      lang,
      "I'm sorry the apartment wasn't ready. I'm getting a time from cleaning and I'll write it here. You don't have to wait inside.",
      "Es tut mir leid, dass die Wohnung nicht fertig war. Ich hole eine Uhrzeit von der Reinigung und schreibe sie hierher. Du musst nicht drin warten.",
    );
  } else if (playbook.id === "appliance") {
    const name = applianceName(ctx.text, "en");
    const nameDe = applianceName(ctx.text, "de");
    const urgent = /fridge|kühl|kuehl|oven|backofen/i.test(ctx.text);
    plan.team = "maintenance";
    plan.urgency = urgent ? "high" : "normal";
    plan.status = "open";
    plan.scope = "unit";
    plan.title = `${name[0].toUpperCase()}${name.slice(1)} out`;
    plan.guestMessage = say(
      lang,
      `The ${name} in ${ctx.unitName} is out. ${urgent ? "Someone will look at it today." : "Use the sink for tonight. Someone will look at it by tomorrow morning."} I've put it on the apartment, so the next guest doesn't walk into the same fault.`,
      `Die ${nameDe} in ${ctx.unitName} geht nicht. ${urgent ? "Jemand schaut heute danach." : "Nimm heute Abend das Spülbecken. Bis morgen früh schaut jemand danach."} Es steht an der Wohnung, damit der nächste Gast nicht dasselbe vorfindet.`,
    );
    plan.summary = `${name} is down in ${ctx.unitName}. The guest has a workaround. The ticket stays with the apartment until maintenance closes the repair, because the next stay inherits it. ${ctx.guest} is here ${dates}.`;
    plan.facts.push({ label: "Fault", value: name }, { label: "Workaround told", value: urgent ? "Same-day visit" : "Hand wash tonight" });
    plan.suggestedReply = "";
  } else if (playbook.id === "noise" && phase === "guide") {
    plan.status = "waiting_guest";
    plan.handledBy = "ai";
    plan.team = "guest-care";
    plan.urgency = "normal";
    plan.title = "Noise, quiet hours sent";
    plan.guestMessage = say(
      lang,
      `Quiet hours here are ${ctx.quietHours}. If it is someone in the building, we can ask them. You don't have to knock. Tell me if it keeps going and the local team will step in.`,
      `Die Ruhezeiten hier sind ${ctx.quietHours}. Wenn es jemand im Haus ist, können wir das ansprechen. Du musst nicht klopfen. Schreib mir, wenn es weitergeht, dann geht das lokale Team hin.`,
    );
    plan.summary = `${ctx.guest} in ${ctx.unitName} reported noise. Quiet hours were sent. Waiting to see if it continues before waking the local team.`;
    plan.facts.push({ label: "Quiet hours", value: ctx.quietHours });
    plan.suggestedReply = say(
      lang,
      "If it is still going, tell me which direction it comes from, and I'll send the local team. You don't need to leave the apartment.",
      "Wenn es weitergeht, schreib mir, aus welcher Richtung es kommt, dann schicke ich das lokale Team. Du musst die Wohnung nicht verlassen.",
    );
  } else if (playbook.id === "noise") {
    plan.team = "local";
    plan.urgency = hour >= 22 ? "urgent" : "high";
    plan.status = "open";
    plan.title = "Noise needs the local team";
    plan.guestMessage = say(
      lang,
      "I'm asking the local team to deal with it. You don't have to knock on any doors. We'll write here once someone is on it.",
      "Ich bitte das lokale Team, sich darum zu kümmern. Du musst an keine Tür klopfen. Wir schreiben, sobald jemand dran ist.",
    );
    plan.summary = `Noise is still going for ${ctx.guest} in ${ctx.unitName}. Local team should go. Do not name any other guest. It is ${hour}:00 in Berlin.`;
    plan.suggestedReply = say(
      lang,
      "The local team has this. Stay inside, and write if it gets worse.",
      "Das lokale Team hat es. Bleib drin, und schreib, wenn es schlimmer wird.",
    );
  } else if (playbook.id === "invoice" && phase === "resolve") {
    const nights = nightsBetween(ctx.checkIn, ctx.checkOut);
    plan.status = "resolved";
    plan.handledBy = "ai";
    plan.team = "guest-care";
    plan.title = "Bill explained";
    plan.guestMessage = say(
      lang,
      `Your stay is ${nights} nights at €${ctx.rate} a night, €${ctx.total} in all, booked on ${ctx.channel}. The city tax is €${ctx.tax}, separate from the nightly rate. It was taken with the booking.`,
      `Dein Aufenthalt sind ${nights} Nächte zu €${ctx.rate}, zusammen €${ctx.total}, gebucht über ${ctx.channel}. Die City Tax beträgt €${ctx.tax} und ist nicht im Nachtpreis enthalten. Sie wurde mit der Buchung eingezogen.`,
    );
    plan.summary = `Explained the bill to ${ctx.guest}. No dispute. €${ctx.total} plus €${ctx.tax} city tax on ${ctx.channel}.`;
    plan.facts.push({ label: "Breakdown", value: `${nights} × €${ctx.rate} = €${ctx.total}, city tax €${ctx.tax}` });
  } else if (playbook.id === "invoice") {
    plan.team = "finance";
    plan.status = "open";
    plan.urgency = "normal";
    plan.title = "Charge questioned";
    plan.guestMessage = say(
      lang,
      "I've passed the charge to finance. They'll look at the booking and write here. You don't need to pay anything extra meanwhile.",
      "Ich habe die Belastung an die Buchhaltung gegeben. Sie schauen sich die Buchung an und schreiben hier. Bis dahin musst du nichts zusätzlich zahlen.",
    );
    plan.summary = `${ctx.guest} is questioning a charge on a ${ctx.channel} booking for ${ctx.unitName}. Total on the reservation is €${ctx.total} plus €${ctx.tax} city tax. Do not promise a refund. Finance decides.`;
    plan.facts.push({ label: "Do not promise", value: "Any refund. Finance owns the number." });
    plan.suggestedReply = say(
      lang,
      "Finance has the booking. I'll write here once they have looked. Nothing further is due from you today.",
      "Die Buchhaltung hat die Buchung. Ich schreibe, sobald sie geschaut haben. Heute wird nichts weiter fällig.",
    );
  } else if (playbook.id === "safety") {
    plan.team = "maintenance";
    plan.urgency = "urgent";
    plan.status = "open";
    plan.scope = "building";
    plan.title = "Safety, someone has to go";
    plan.guestMessage = say(
      lang,
      "Please don't try to fix this yourself. I'm getting someone to the apartment today. If you smell gas or water is spreading, leave and write 'left' here.",
      "Bitte versuch nicht, das selbst zu richten. Ich schicke heute jemanden in die Wohnung. Wenn du Gas riechst oder Wasser läuft, geh raus und schreib hier „raus“.",
    );
    plan.summary = `${ctx.guest} reported a safety issue in ${ctx.unitName}, ${ctx.address}. A person decides whether they move. Maintenance owns the fault, the local team owns the guest. Their words: “${ctx.text.trim()}”.`;
    plan.steps = [
      "Read their exact words before you reply again.",
      "If they write 'left', find them a bed before you discuss the cause.",
      ...playbook.steps,
    ];
    plan.suggestedReply = say(
      lang,
      "Are you still in the apartment, and is anyone with you? I'm getting someone there today.",
      "Bist du noch in der Wohnung, und ist jemand bei dir? Ich schicke heute jemanden hin.",
    );
  }

  if (!plan.guestMessage) {
    plan.guestMessage = say(
      lang,
      "A person on our team is looking at this and will write here.",
      "Jemand aus dem Team schaut sich das an und schreibt hier.",
    );
    plan.summary = `${ctx.guest} in ${ctx.unitName}: ${ctx.text.trim()}`;
  }

  return plan;
}

export function mergeGuestMessage(lang: Lang, unitName: string) {
  return say(
    lang,
    `You aren't the only one. This is the building, and maintenance is already on it. We'll write here when someone is on the way. You don't have to wait in ${unitName}.`,
    `Du bist nicht allein. Es betrifft das Haus, und die Technik ist schon dran. Wir schreiben, wenn jemand unterwegs ist. Du musst in ${unitName} nicht warten.`,
  );
}

export function repeatGuide(lang: Lang) {
  return say(
    lang,
    "The steps are just above. Try them if you haven't, and tell me in one line if it is still wrong. Then I'll send a person.",
    "Die Schritte stehen direkt darüber. Probier sie, falls noch nicht, und schreib mir in einem Satz, wenn es immer noch nicht geht. Dann schicke ich einen Menschen.",
  );
}

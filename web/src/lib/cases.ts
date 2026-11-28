import { PLAYBOOK_BY_ID, PLAYBOOKS, STAFF, UNITS, staffFor } from "@/lib/catalog";
import { sql } from "@/lib/db";
import {
  buildPlan,
  classify,
  detectLang,
  mergeGuestMessage,
  repeatGuide,
  type CaseContext,
  type FactDraft,
} from "@/lib/play";
import { employeeBrief } from "@/lib/brief";
import { berlinDate, berlinHour, berlinStamp, deadlineFor, nightsBetween, type DueWindow } from "@/lib/time";
import type {
  DeskSnapshot,
  GuestCare,
  GuestSnapshot,
  Lang,
  Learned,
  Playbook,
  Scope,
  Staff,
  Team,
  Ticket,
  TicketStatus,
  Urgency,
} from "@/lib/types";

type Row = Record<string, unknown>;

const TEAMS = new Set(["guest-care", "cleaning", "maintenance", "local", "finance"]);
const STATUSES = new Set(["open", "in_progress", "waiting_guest", "resolved"]);
const URGENCIES = new Set(["low", "normal", "high", "urgent"]);
const MERGE = new Set(["hot_water", "safety"]);

const hits = new Map<string, number[]>();

let chain: Promise<unknown> = Promise.resolve();

function withLock<T>(fn: () => Promise<T>): Promise<T> {
  const run = chain.then(fn, fn);
  chain = run.then(
    () => undefined,
    () => undefined,
  );
  return run;
}

export class CaseError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function asJson<T>(value: unknown, fallback: T): T {
  if (value == null) return fallback;
  if (typeof value === "string") {
    try {
      return JSON.parse(value) as T;
    } catch {
      return fallback;
    }
  }
  return value as T;
}

function stamp(value: unknown) {
  if (value instanceof Date) return value.toISOString();
  if (typeof value === "string" && value) return new Date(value).toISOString();
  return new Date().toISOString();
}

function bool(value: unknown) {
  return value === true || value === "t" || value === "true" || value === 1;
}

function limited(id: string) {
  const now = Date.now();
  const recent = (hits.get(id) ?? []).filter((time) => now - time < 5 * 60 * 1000);
  if (recent.length >= 40) return true;
  recent.push(now);
  hits.set(id, recent);
  return false;
}

function assertId(value: string, label: string) {
  if (!/^[a-z0-9-]{1,48}$/i.test(value)) {
    throw new CaseError(400, `${label} is not valid.`);
  }
}

async function touch() {
  await sql("update meta set value = (value::int + 1)::text where key = 'revision'");
}

async function nextCode() {
  const rows = await sql<{ value: string }>("select value from meta where key = 'ticket_seq'");
  const current = Number(rows[0]?.value ?? "2400");
  const next = current + 1;
  await sql("update meta set value = $1 where key = 'ticket_seq'", [String(next)]);
  return `ARB-${next}`;
}

function materialize(row: Row): Playbook {
  const base = PLAYBOOK_BY_ID[String(row.id)];
  const fallback = base ?? PLAYBOOKS[0];
  return {
    ...fallback,
    id: String(row.id),
    title: String(row.title),
    solvable: row.solvable as Playbook["solvable"],
    team: row.team as Team,
    urgency: row.urgency as Urgency,
    scope: row.scope as Scope,
    confidence: Number(row.confidence),
    timesSeen: Number(row.times_seen),
    timesCorrected: Number(row.times_corrected),
    steps: asJson<string[]>(row.steps, fallback.steps),
    learned: asJson<Learned[]>(row.learned, []),
  };
}

async function loadPlaybooks() {
  const rows = await sql<Row>("select * from playbooks");
  return rows.map(materialize).filter((playbook) => PLAYBOOK_BY_ID[playbook.id]);
}

async function ensureSeeded() {
  const ready = await sql<{ value: string }>("select value from meta where key = 'ready'");
  if (ready[0]?.value === "yes") {
    await ensureLockout();
    return;
  }
  const rows = await sql<{ c: number }>("select count(*)::int as c from playbooks");
  if (Number(rows[0]?.c ?? 0) > 0) {
    await sql(
      "truncate table learnings, events, ticket_facts, ticket_steps, ticket_links, tickets, messages, conversations, playbooks, reservations, staff, units, meta",
    );
  }
  await seed();
}

type StayRow = Row & {
  reservation_id: string;
  guest_name: string;
  guest_language: string;
  channel: string;
  check_in: string;
  check_out: string;
  guests: number;
  nightly_rate: number;
  total_amount: number;
  city_tax: number;
  stay_status: string;
  unit_id: string;
  building_id: string;
  unit_name: string;
  city: string;
  district: string;
  address: string;
  bedrooms: number;
  sqm: number;
  wifi_ssid: string;
  wifi_password: string;
  access_code: string;
  access_notes: string;
  access_notes_de: string;
  heating_notes: string;
  heating_notes_de: string;
  quiet_hours: string;
  boiler: string;
  last_maintenance: string;
  cleanliness: number;
  parking: string;
  turnover_ready: boolean;
  same_day_turnover: boolean;
  hotspot: boolean;
  image: string;
};

async function loadStay(reservationId: string) {
  const rows = await sql<StayRow>(
    `select r.id as reservation_id, r.guest_name, r.guest_language, r.channel, r.check_in, r.check_out,
            r.guests, r.nightly_rate, r.total_amount, r.city_tax, r.status as stay_status,
            u.id as unit_id, u.building_id, u.name as unit_name, u.city, u.district, u.address,
            u.bedrooms, u.sqm, u.wifi_ssid, u.wifi_password, u.access_code, u.access_notes, u.access_notes_de,
            u.heating_notes, u.heating_notes_de, u.quiet_hours, u.boiler, u.last_maintenance, u.cleanliness,
            u.parking, u.turnover_ready, u.same_day_turnover, u.hotspot, u.image
     from reservations r join units u on u.id = r.unit_id where r.id = $1`,
    [reservationId],
  );
  return rows[0] ?? null;
}

function toContext(stay: StayRow, text: string, lang: Lang): CaseContext {
  return {
    lang,
    today: berlinDate(0),
    guest: stay.guest_name,
    firstName: stay.guest_name.split(" ")[0],
    channel: stay.channel,
    stayStatus: stay.stay_status,
    checkIn: stay.check_in,
    checkOut: stay.check_out,
    guests: Number(stay.guests),
    rate: Number(stay.nightly_rate),
    total: Number(stay.total_amount),
    tax: Number(stay.city_tax),
    unitName: stay.unit_name,
    city: stay.city,
    address: stay.address,
    wifiSsid: stay.wifi_ssid,
    wifiPassword: stay.wifi_password,
    accessCode: stay.access_code,
    accessNotes: stay.access_notes,
    accessNotesDe: stay.access_notes_de,
    heatingNotes: stay.heating_notes,
    heatingNotesDe: stay.heating_notes_de,
    quietHours: stay.quiet_hours,
    boiler: stay.boiler,
    lastMaintenance: stay.last_maintenance,
    cleanliness: Number(stay.cleanliness),
    turnoverReady: bool(stay.turnover_ready),
    sameDayTurnover: bool(stay.same_day_turnover),
    hotspot: bool(stay.hotspot),
    text,
  };
}

async function conversationFor(reservationId: string) {
  const existing = await sql<{ id: string }>(
    "select id from conversations where reservation_id = $1 order by created_at asc limit 1",
    [reservationId],
  );
  if (existing[0]) return existing[0].id;
  const id = crypto.randomUUID();
  await sql("insert into conversations (id, reservation_id) values ($1, $2)", [id, reservationId]);
  return id;
}

async function priorPlaybooks(conversationId: string) {
  const rows = await sql<{ playbook_id: string }>(
    "select distinct playbook_id from messages where conversation_id = $1 and playbook_id is not null and role <> 'guest'",
    [conversationId],
  );
  return rows.map((row) => row.playbook_id);
}

async function addMessage(
  conversationId: string,
  role: "guest" | "arbio" | "host",
  author: string,
  body: string,
  playbookId: string | null,
) {
  const id = crypto.randomUUID();
  await sql(
    "insert into messages (id, conversation_id, role, author, body, playbook_id) values ($1,$2,$3,$4,$5,$6)",
    [id, conversationId, role, author, body, playbookId],
  );
  return id;
}

async function addEvent(ticketId: string | null, kind: string, body: string) {
  await sql("insert into events (id, ticket_id, kind, body) values ($1,$2,$3,$4)", [
    crypto.randomUUID(),
    ticketId,
    kind,
    body,
  ]);
}

function parseDue(value: string | undefined) {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  const delta = date.getTime() - Date.now();
  const day = 24 * 60 * 60 * 1000;
  if (delta < -30 * day || delta > 400 * day) return null;
  return date.toISOString();
}

function slaDate(urgency: Urgency) {
  const minutes = { urgent: 45, high: 120, normal: 8 * 60, low: 24 * 60 }[urgency];
  return new Date(Date.now() + minutes * 60 * 1000).toISOString();
}

async function writeFacts(ticketId: string, facts: FactDraft[]) {
  await sql("delete from ticket_facts where ticket_id = $1", [ticketId]);
  for (let index = 0; index < facts.length; index += 1) {
    await sql(
      "insert into ticket_facts (id, ticket_id, position, label, value) values ($1,$2,$3,$4,$5)",
      [crypto.randomUUID(), ticketId, index, facts[index].label, facts[index].value],
    );
  }
}

async function writeSteps(ticketId: string, steps: string[], learned = false) {
  await sql("delete from ticket_steps where ticket_id = $1", [ticketId]);
  for (let index = 0; index < steps.length; index += 1) {
    await sql(
      "insert into ticket_steps (id, ticket_id, position, text, done, learned) values ($1,$2,$3,$4,false,$5)",
      [crypto.randomUUID(), ticketId, index, steps[index], learned && index === steps.length - 1],
    );
  }
}

async function bumpSeen(playbookId: string) {
  await sql("update playbooks set times_seen = times_seen + 1 where id = $1", [playbookId]);
}

async function createTicket(conversationId: string, stay: StayRow, plan: NonNullable<ReturnType<typeof buildPlan>>) {
  const id = crypto.randomUUID();
  const code = await nextCode();
  const owner = plan.assignOwner ? staffFor(plan.team, stay.city) : null;
  await sql(
    `insert into tickets (
      id, code, conversation_id, playbook_id, unit_id, building_id, title, summary, guest_update,
      suggested_reply, team, status, urgency, handled_by, scope, confidence, owner_id, sla_due
    ) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18)`,
    [
      id,
      code,
      conversationId,
      plan.playbook!.id,
      stay.unit_id,
      stay.building_id,
      plan.title,
      plan.summary,
      plan.guestMessage,
      plan.suggestedReply,
      plan.team,
      plan.status,
      plan.urgency,
      plan.handledBy,
      plan.scope,
      plan.playbook!.confidence,
      owner?.id ?? null,
      plan.status === "resolved" ? null : slaDate(plan.urgency),
    ],
  );
  await sql("insert into ticket_links (ticket_id, reservation_id) values ($1,$2)", [id, stay.reservation_id]);
  await writeFacts(id, plan.facts);
  await writeSteps(id, plan.steps);
  const ownerLine = owner
    ? `${owner.name} owns the drop.`
    : plan.status === "resolved"
      ? "Arbio closed it."
      : plan.status === "waiting_guest"
        ? "Waiting on the guest."
        : "Needs an owner.";
  await addEvent(id, "opened", `${code} opened. ${plan.title}. ${ownerLine}`);
  await bumpSeen(plan.playbook!.id);
  return id;
}

async function openTicket(playbookId: string, column: "building_id" | "reservation", value: string) {
  if (column === "building_id") {
    return sql<Row>(
      `select * from tickets where playbook_id = $1 and building_id = $2 and status <> 'resolved' order by updated_at desc limit 1`,
      [playbookId, value],
    );
  }
  return sql<Row>(
    `select t.* from tickets t
     join ticket_links l on l.ticket_id = t.id
     where t.playbook_id = $1 and l.reservation_id = $2 and t.status <> 'resolved'
     order by t.updated_at desc limit 1`,
    [playbookId, value],
  );
}

async function applyGuestMessage(reservationId: string, text: string) {
  const stay = await loadStay(reservationId);
  if (!stay) throw new CaseError(404, "That stay is not in the sample portfolio.");
  const conversationId = await conversationFor(reservationId);
  const playbooks = await loadPlaybooks();
  const prior = await priorPlaybooks(conversationId);
  const decision = classify(text, playbooks, prior);
  const lang = decision.lang || detectLang(text);
  const ctx = toContext(stay, text, lang);
  await addMessage(conversationId, "guest", stay.guest_name, text.trim(), null);

  if (!decision.playbook) {
    const plan = buildPlan({ phase: decision.phase, playbook: null, ctx });
    await addMessage(conversationId, "arbio", "Arbio", plan.guestMessage, null);
    await touch();
    return;
  }

  const plan = buildPlan({ phase: decision.phase, playbook: decision.playbook, ctx });
  const playbookId = decision.playbook.id;

  if (MERGE.has(playbookId)) {
    const building = await openTicket(playbookId, "building_id", stay.building_id);
    const existing = building[0];
    if (existing) {
      await widenTicket(existing, stay, ctx.lang, text.trim());
      await addMessage(conversationId, "arbio", "Arbio", mergeGuestMessage(ctx.lang, stay.unit_name), playbookId);
      await bumpSeen(playbookId);
      await touch();
      return;
    }
  }

  const current = await openTicket(playbookId, "reservation", reservationId);
  const ticket = current[0];
  if (ticket && plan.phase === "guide" && ticket.status === "waiting_guest") {
    await addMessage(conversationId, "arbio", "Arbio", repeatGuide(ctx.lang), playbookId);
    await touch();
    return;
  }
  if (ticket && plan.phase === "resolve") {
    await addMessage(conversationId, "arbio", "Arbio", plan.guestMessage, playbookId);
    await touch();
    return;
  }
  if (ticket) {
    await advanceTicket(ticket, stay, plan, text.trim());
    await addMessage(conversationId, "arbio", "Arbio", plan.guestMessage, playbookId);
    await bumpSeen(playbookId);
    await touch();
    return;
  }

  if (plan.phase === "resolve") {
    const previous = await sql<{ id: string }>(
      `select t.id from tickets t
       join ticket_links l on l.ticket_id = t.id
       where t.playbook_id = $1 and l.reservation_id = $2 and t.status = 'resolved' limit 1`,
      [playbookId, reservationId],
    );
    if (previous[0] && playbookId === "wifi") {
      await addMessage(conversationId, "arbio", "Arbio", plan.guestMessage, playbookId);
      await touch();
      return;
    }
  }

  await addMessage(conversationId, "arbio", "Arbio", plan.guestMessage, playbookId);
  await createTicket(conversationId, stay, plan);
  await touch();
}

async function widenTicket(ticket: Row, stay: StayRow, lang: Lang, text: string) {
  const linked = await sql<{ reservation_id: string }>(
    "select reservation_id from ticket_links where ticket_id = $1",
    [ticket.id],
  );
  const known = linked.some((row) => row.reservation_id === stay.reservation_id);
  if (!known) {
    await sql("insert into ticket_links (ticket_id, reservation_id) values ($1,$2)", [
      ticket.id,
      stay.reservation_id,
    ]);
    const summary = `${ticket.summary} Also reported by ${stay.guest_name} in ${stay.unit_name}: “${text}”.`;
    await sql(
      `update tickets set scope = 'building', summary = $2, updated_at = now(),
        title = case when title not like '%building%' then title || ' · building' else title end
       where id = $1`,
      [ticket.id, summary],
    );
    await sql(
      "insert into ticket_facts (id, ticket_id, position, label, value) values ($1,$2,50,$3,$4)",
      [crypto.randomUUID(), ticket.id, "Also in the building", `${stay.guest_name} · ${stay.unit_name}`],
    );
  } else {
    await sql("update tickets set updated_at = now() where id = $1", [ticket.id]);
  }
  await addEvent(
    String(ticket.id),
    "widened",
    known
      ? `${stay.guest_name} wrote again about the same building fault.`
      : `${stay.guest_name} in ${stay.unit_name} has the same fault. One ticket now covers the building.`,
  );
  void lang;
}

async function advanceTicket(ticket: Row, stay: StayRow, plan: ReturnType<typeof buildPlan>, text: string) {
  const teamChanged = ticket.team !== plan.team;
  await sql(
    `update tickets set title = $2, summary = $3, guest_update = $4, suggested_reply = $5,
      team = $6, status = $7, urgency = $8, handled_by = $9, scope = $10, confidence = $11,
      owner_id = case when $12 then null else owner_id end, sla_due = $13, updated_at = now()
     where id = $1`,
    [
      ticket.id,
      plan.title,
      plan.summary,
      plan.guestMessage,
      plan.suggestedReply,
      plan.team,
      plan.status,
      plan.urgency,
      plan.handledBy,
      plan.scope,
      plan.playbook?.confidence ?? ticket.confidence,
      teamChanged,
      plan.status === "resolved" ? null : slaDate(plan.urgency),
    ],
  );
  await writeFacts(String(ticket.id), plan.facts);
  await writeSteps(String(ticket.id), plan.steps);
  await addEvent(
    String(ticket.id),
    "updated",
    `${stay.guest_name} wrote again: “${text}”. ${teamChanged ? `Moved to ${labelTeam(plan.team)}. Needs an owner.` : "The ticket was updated."}`,
  );
}

function labelTeam(team: string) {
  return (
    {
      "guest-care": "guest care",
      cleaning: "cleaning",
      maintenance: "maintenance",
      local: "the local team",
      finance: "finance",
    } as Record<string, string>
  )[team] ?? team;
}

async function seed() {
  for (const unit of UNITS) {
    await sql(
      `insert into units (
        id, building_id, name, city, district, address, bedrooms, max_guests, sqm, wifi_ssid, wifi_password,
        access_type, access_code, access_notes, access_notes_de, heating_notes, heating_notes_de, quiet_hours, boiler, last_maintenance,
        cleanliness, parking, turnover_ready, same_day_turnover, hotspot, image
      ) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,'smart',$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,$23,$24,$25)`,
      [
        unit.id, unit.buildingId, unit.name, unit.city, unit.district, unit.address, unit.bedrooms,
        unit.maxGuests, unit.sqm, unit.wifiSsid, unit.wifiPassword, unit.accessCode, unit.accessNotes, unit.accessNotesDe,
        unit.heatingNotes, unit.heatingNotesDe, unit.quietHours, unit.boiler, unit.lastMaintenance, unit.cleanliness,
        unit.parking, unit.turnoverReady, unit.sameDayTurnover, unit.hotspot, unit.image,
      ],
    );
  }
  for (const person of STAFF) {
    await sql("insert into staff (id, name, team, city, role) values ($1,$2,$3,$4,$5)", [
      person.id, person.name, person.team, person.city, person.role,
    ]);
  }
  const stays = [
    ["lena", "bergmann-4a", "Lena Vogt", "en", "Direct", -2, 3, 2, 132, 35, "in_house"],
    ["elias", "bergmann-4c", "Elias Kranz", "en", "Airbnb", -1, 2, 3, 189, 42, "in_house"],
    ["jonas", "hopsagasse", "Jonas Berger", "de", "Booking.com", 0, 3, 2, 148, 28, "arriving"],
    ["sofia", "yuma", "Sofia Marin", "en", "Direct", -1, 1, 2, 96, 12, "in_house"],
    ["mara", "elb-2", "Mara Okonkwo", "en", "Booking.com", -1, 4, 2, 121, 40, "in_house"],
    ["henrik", "elb-5", "Henrik Dahl", "de", "Direct", -1, 2, 1, 121, 24, "in_house"],
  ] as const;
  for (const stay of stays) {
    const checkIn = berlinDate(stay[5]);
    const checkOut = berlinDate(stay[6]);
    const total = nightsBetween(checkIn, checkOut) * stay[8];
    await sql(
      `insert into reservations (
        id, unit_id, guest_name, guest_language, channel, check_in, check_out, guests, nightly_rate, total_amount, city_tax, status
      ) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)`,
      [stay[0], stay[1], stay[2], stay[3], stay[4], checkIn, checkOut, stay[7], stay[8], total, stay[9], stay[10]],
    );
  }
  for (const playbook of PLAYBOOKS) {
    await sql(
      `insert into playbooks (
        id, title, solvable, team, urgency, scope, confidence, times_seen, times_corrected, steps, learned
      ) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::jsonb,$11::jsonb)`,
      [
        playbook.id, playbook.title, playbook.solvable, playbook.team, playbook.urgency, playbook.scope,
        playbook.confidence, playbook.timesSeen, playbook.timesCorrected,
        JSON.stringify(playbook.steps), JSON.stringify(playbook.learned),
      ],
    );
  }
  await sql("insert into meta (key, value) values ('ticket_seq', '2400'), ('revision', '0')");
  await applyGuestMessage("elias", "The heating doesn't seem to work. The apartment is really cold.");
  await applyGuestMessage("lena", "Could we get two extra towels?");
  await applyGuestMessage("sofia", "What's the wifi password?");
  await applyGuestMessage("jonas", JONAS_LOCKOUT);
  await sql("insert into meta (key, value) values ('ready', 'yes')");
}

const JONAS_LOCKOUT =
  "Ich stehe im Regen vor der Haustür. Die Tastatur blinkt nur rot, der Code geht nicht, und ich bin ausgesperrt.";

const KEYPAD_STEPS = [
  "Do not send the code again. It is already the one on file, and the keypad is not taking it.",
  "Someone from the local team goes to the street door. Tell the guest when that person is close.",
  "Stay on the chat with them until they are inside. Do not ask them to force the door.",
];

async function ensureLockout() {
  const existing = await sql<{ id: string }>(
    `select m.id from messages m
     join conversations c on c.id = m.conversation_id
     where c.reservation_id = 'jonas' and m.body ilike '%Tastatur%'
     limit 1`,
  );
  if (!existing[0]) {
    await applyGuestMessage("jonas", JONAS_LOCKOUT);
    return;
  }
  const tickets = await sql<{ id: string }>(
    `select t.id from tickets t
     join ticket_links l on l.ticket_id = t.id
     where l.reservation_id = 'jonas' and t.title = 'Keypad needs a person' and t.status <> 'resolved'
     limit 1`,
  );
  const ticket = tickets[0];
  if (!ticket) return;
  const first = await sql<{ text: string }>(
    "select text from ticket_steps where ticket_id = $1 order by position asc limit 1",
    [ticket.id],
  );
  if (String(first[0]?.text ?? "").startsWith("Release the door code")) {
    await writeSteps(ticket.id, KEYPAD_STEPS);
  }
}

export function postGuestMessage(reservationId: string, text: string) {
  return withLock(async () => {
    await ensureSeeded();
    assertId(reservationId, "Stay");
    const body = text.trim();
    if (!body) throw new CaseError(400, "Write a message first.");
    if (body.length > 2000) throw new CaseError(400, "That message is too long.");
    if (limited(reservationId)) throw new CaseError(429, "Too many messages. Wait a minute.");
    await applyGuestMessage(reservationId, body);
    return guestSnapshot(reservationId);
  });
}

export function resetSample() {
  return withLock(async () => {
    await sql(
      `truncate table learnings, events, ticket_facts, ticket_steps, ticket_links, tickets, messages, conversations, playbooks, reservations, staff, units, meta`,
    );
    await seed();
    return deskSnapshot();
  });
}

export function readGuest(reservationId: string) {
  return withLock(async () => {
    await ensureSeeded();
    if (reservationId) assertId(reservationId, "Stay");
    return guestSnapshot(reservationId || "lena");
  });
}

export function readDesk() {
  return withLock(async () => {
    await ensureSeeded();
    return deskSnapshot();
  });
}

async function guestSnapshot(reservationId: string): Promise<GuestSnapshot> {
  const stays = await sql<Row>(
    `select r.id, r.guest_name, r.check_in, r.check_out, r.status, u.name as unit_name, u.city, u.district, u.image
     from reservations r join units u on u.id = r.unit_id order by u.city, r.guest_name`,
  );
  const stay = await loadStay(reservationId);
  if (!stay) return { stays: stays.map(stayOption), active: null };
  const conversation = await sql<{ id: string }>(
    "select id from conversations where reservation_id = $1 limit 1",
    [reservationId],
  );
  const messages = conversation[0]
    ? await sql<Row>(
        "select id, role, author, body, created_at from messages where conversation_id = $1 order by created_at asc",
        [conversation[0].id],
      )
    : [];
  const care = await careFor(reservationId);
  const today = berlinDate(0);
  const hour = berlinHour();
  const accessAvailable =
    stay.check_in < today || (stay.check_in === today && (hour >= 15 || stay.stay_status === "in_house"));
  const german = stay.guest_language === "de";
  return {
    stays: stays.map(stayOption),
    active: {
      reservationId,
      guest: stay.guest_name,
      firstName: stay.guest_name.split(" ")[0],
      language: stay.guest_language,
      unitName: stay.unit_name,
      city: stay.city,
      district: stay.district,
      address: stay.address,
      checkIn: stay.check_in,
      checkOut: stay.check_out,
      guests: Number(stay.guests),
      bedrooms: Number(stay.bedrooms),
      sqm: Number(stay.sqm),
      status: stay.stay_status,
      quietHours: stay.quiet_hours,
      parking: stay.parking,
      image: stay.image,
      trip: {
        wifiSsid: stay.wifi_ssid,
        wifiPassword: stay.wifi_password,
        accessAvailable,
        accessCode: accessAvailable ? stay.access_code : null,
        accessNotes: german ? stay.access_notes_de : stay.access_notes,
        quietHours: stay.quiet_hours,
        nightlyRate: Number(stay.nightly_rate),
        stayTotal: Number(stay.total_amount),
        cityTax: Number(stay.city_tax),
        nights: nightsBetween(stay.check_in, stay.check_out),
        channel: stay.channel,
      },
      messages: messages.map((message) => ({
        id: String(message.id),
        role: message.role as "guest" | "arbio" | "host",
        author: String(message.author),
        body: String(message.body),
        createdAt: stamp(message.created_at),
      })),
      care,
    },
  };
}

function stayOption(row: Row) {
  return {
    id: String(row.id),
    guest: String(row.guest_name),
    unitName: String(row.unit_name),
    city: String(row.city),
    district: String(row.district),
    checkIn: String(row.check_in),
    checkOut: String(row.check_out),
    status: String(row.status),
    image: String(row.image),
  };
}

async function careFor(reservationId: string): Promise<GuestCare> {
  const rows = await sql<Row>(
    `select t.title, t.guest_update, t.status, t.urgency from tickets t
     join ticket_links l on l.ticket_id = t.id
     where l.reservation_id = $1
     order by t.updated_at desc limit 1`,
    [reservationId],
  );
  const ticket = rows[0];
  if (!ticket) return null;
  const status = String(ticket.status);
  return {
    tone: status === "resolved" ? "done" : status === "waiting_guest" ? "quiet" : "moving",
    title: String(ticket.title),
    detail: String(ticket.guest_update),
  };
}

function mapStaff(row: Row | undefined): Staff | null {
  if (!row?.id) return null;
  return {
    id: String(row.id),
    name: String(row.name),
    team: row.team as Team,
    city: String(row.city),
    role: String(row.role),
  };
}

async function deskSnapshot(): Promise<DeskSnapshot> {
  const revisionRows = await sql<{ value: string }>("select value from meta where key = 'revision'");
  const staffRows = await sql<Row>("select * from staff order by name");
  const staff = staffRows.map((row) => mapStaff(row)!);
  const staffById = new Map(staff.map((person) => [person.id, person]));
  const ticketRows = await sql<Row>(
    `select t.*, u.name as unit_name, u.city, u.district, u.address,
            u.access_notes, u.heating_notes, u.boiler, u.quiet_hours, u.cleanliness, u.last_maintenance,
            r.id as reservation_id, r.guest_name, r.guest_language, r.channel, r.check_in, r.check_out,
            r.guests, r.status as stay_status, r.nightly_rate, r.total_amount, r.city_tax, r.unit_id,
            p.title as playbook_title
     from tickets t
     join units u on u.id = t.unit_id
     join conversations c on c.id = t.conversation_id
     join reservations r on r.id = c.reservation_id
     join playbooks p on p.id = t.playbook_id
     order by t.updated_at desc`,
  );
  const facts = await sql<Row>("select * from ticket_facts order by position");
  const steps = await sql<Row>("select * from ticket_steps order by position");
  const links = await sql<Row>(
    `select l.ticket_id, l.reservation_id, r.guest_name, u.name as unit_name, c.id as conversation_id
     from ticket_links l
     join reservations r on r.id = l.reservation_id
     join units u on u.id = r.unit_id
     left join conversations c on c.reservation_id = r.id`,
  );
  const seen = new Set<string>();
  const notes = new Map<string, { accessNotes: string; heatingNotes: string; boiler: string; quietHours: string; cleanliness: number; lastMaintenance: string }>();
  const tickets: Ticket[] = [];
  for (const row of ticketRows) {
    if (seen.has(String(row.id))) continue;
    seen.add(String(row.id));
    notes.set(String(row.id), {
      accessNotes: String(row.access_notes ?? ""),
      heatingNotes: String(row.heating_notes ?? ""),
      boiler: String(row.boiler ?? ""),
      quietHours: String(row.quiet_hours ?? ""),
      cleanliness: Number(row.cleanliness ?? 0),
      lastMaintenance: String(row.last_maintenance ?? ""),
    });
    tickets.push({
      id: String(row.id),
      code: String(row.code),
      conversationId: String(row.conversation_id),
      playbookId: String(row.playbook_id),
      playbookTitle: String(row.playbook_title),
      title: String(row.title),
      summary: String(row.summary),
      guestUpdate: String(row.guest_update),
      suggestedReply: String(row.suggested_reply ?? ""),
      team: row.team as Team,
      status: row.status as TicketStatus,
      urgency: row.urgency as Urgency,
      handledBy: row.handled_by as "ai" | "person",
      scope: row.scope as Scope,
      confidence: Number(row.confidence),
      slaDue: row.sla_due ? stamp(row.sla_due) : null,
      createdAt: stamp(row.created_at),
      updatedAt: stamp(row.updated_at),
      owner: row.owner_id ? staffById.get(String(row.owner_id)) ?? null : null,
      facts: facts
        .filter((fact) => fact.ticket_id === row.id)
        .map((fact) => ({ label: String(fact.label), value: String(fact.value) })),
      steps: steps
        .filter((step) => step.ticket_id === row.id)
        .map((step) => ({
          id: String(step.id),
          text: String(step.text),
          done: bool(step.done),
          learned: bool(step.learned),
        })),
      linked: links
        .filter((link) => link.ticket_id === row.id)
        .map((link) => ({
          reservationId: String(link.reservation_id),
          guest: String(link.guest_name),
          unit: String(link.unit_name),
          conversationId: link.conversation_id ? String(link.conversation_id) : null,
        })),
      stay: {
        reservationId: String(row.reservation_id),
        guest: String(row.guest_name),
        language: String(row.guest_language),
        channel: String(row.channel),
        checkIn: String(row.check_in),
        checkOut: String(row.check_out),
        guests: Number(row.guests),
        status: String(row.stay_status),
        nightlyRate: Number(row.nightly_rate),
        total: Number(row.total_amount),
        cityTax: Number(row.city_tax),
        unitId: String(row.unit_id),
        unitName: String(row.unit_name),
        city: String(row.city),
        district: String(row.district),
        address: String(row.address),
        buildingId: String(row.building_id),
      },
      brief: null,
    });
  }
  const messages = await sql<Row>("select * from messages order by created_at asc");
  const latestGuest = new Map<string, string>();
  for (const message of messages) {
    if (message.role === "guest") latestGuest.set(String(message.conversation_id), String(message.body));
  }
  for (const ticket of tickets) {
    const note = notes.get(ticket.id);
    ticket.brief = employeeBrief({
      playbookId: ticket.playbookId,
      guestUpdate: ticket.guestUpdate,
      team: ticket.team,
      status: ticket.status,
      slaDue: ticket.slaDue,
      facts: ticket.facts,
      guestWords: latestGuest.get(ticket.conversationId) ?? "",
      stay: ticket.stay,
      accessNotes: note?.accessNotes ?? "",
      heatingNotes: note?.heatingNotes ?? "",
      boiler: note?.boiler ?? "",
      quietHours: note?.quietHours ?? "",
      cleanliness: note?.cleanliness ?? 0,
      lastMaintenance: note?.lastMaintenance ?? "",
    });
  }
  const events = await sql<Row>("select * from events order by created_at desc limit 80");
  const playbookRows = await sql<Row>("select * from playbooks order by times_seen desc");
  return {
    revision: Number(revisionRows[0]?.value ?? 0),
    staff,
    tickets,
    messages: messages.map((message) => ({
      id: String(message.id),
      conversationId: String(message.conversation_id),
      role: message.role as "guest" | "arbio" | "host",
      author: String(message.author),
      body: String(message.body),
      createdAt: stamp(message.created_at),
      playbookId: message.playbook_id ? String(message.playbook_id) : null,
    })),
    events: events.map((event) => ({
      id: String(event.id),
      ticketId: event.ticket_id ? String(event.ticket_id) : null,
      kind: String(event.kind),
      body: String(event.body),
      createdAt: stamp(event.created_at),
    })),
    playbooks: playbookRows.map((row) => {
      const playbook = materialize(row);
      return {
        id: playbook.id,
        title: playbook.title,
        solvable: playbook.solvable,
        team: playbook.team,
        urgency: playbook.urgency,
        scope: playbook.scope,
        confidence: playbook.confidence,
        timesSeen: playbook.timesSeen,
        timesCorrected: playbook.timesCorrected,
        steps: playbook.steps,
        learned: playbook.learned,
      };
    }),
  };
}

type TicketAction = {
  action: string;
  staffId?: string;
  note?: string;
  shareWithGuests?: boolean;
  step?: string;
  team?: string;
  status?: string;
  urgency?: string;
  when?: string;
  due?: string;
  body?: string;
  stepId?: string;
  result?: string;
  notify?: boolean;
};

export function actOnTicket(ticketId: string, action: TicketAction) {
  return withLock(async () => {
    await ensureSeeded();
    assertId(ticketId, "Ticket");
    const tickets = await sql<Row>("select * from tickets where id = $1", [ticketId]);
    const ticket = tickets[0];
    if (!ticket) throw new CaseError(404, "That ticket is gone.");
    const staff = action.staffId ? STAFF.find((person) => person.id === action.staffId) : STAFF[0];
    if (!staff) throw new CaseError(400, "Pick who is at the desk.");

    if (action.action === "claim") {
      await sql(
        "update tickets set owner_id = $2, status = case when status = 'open' then 'in_progress' else status end, updated_at = now() where id = $1",
        [ticketId, staff.id],
      );
      await addEvent(ticketId, "claimed", `${staff.name} took ${ticket.code}.`);
    } else if (action.action === "status") {
      if (!action.status || !STATUSES.has(action.status)) throw new CaseError(400, "Unknown status.");
      await sql("update tickets set status = $2, updated_at = now() where id = $1", [ticketId, action.status]);
      const said =
        action.status === "resolved" ? "done" : action.status === "in_progress" ? "in progress" : action.status === "open" ? "pending" : action.status.replaceAll("_", " ");
      await addEvent(ticketId, "status", `${staff.name} set ${ticket.code} to ${said}.`);
      if (action.status === "resolved" && action.notify) {
        await addMessage(
          String(ticket.conversation_id),
          "host",
          staff.name,
          "This is sorted. Write here if something else comes up.",
          String(ticket.playbook_id),
        );
      }
    } else if (action.action === "team") {
      if (!action.team || !TEAMS.has(action.team)) throw new CaseError(400, "Unknown team.");
      await sql(
        "update tickets set team = $2, owner_id = null, status = case when status = 'waiting_guest' then 'open' else status end, handled_by = 'person', updated_at = now() where id = $1",
        [ticketId, action.team],
      );
      await addEvent(ticketId, "team", `${staff.name} moved ${ticket.code} to ${labelTeam(action.team)}. It needs an owner again.`);
    } else if (action.action === "urgency") {
      if (!action.urgency || !URGENCIES.has(action.urgency)) throw new CaseError(400, "Unknown urgency.");
      await sql("update tickets set urgency = $2, sla_due = $3, updated_at = now() where id = $1", [
        ticketId,
        action.urgency,
        slaDate(action.urgency as Urgency),
      ]);
      await addEvent(ticketId, "urgency", `${staff.name} marked ${ticket.code} ${action.urgency}.`);
    } else if (action.action === "when") {
      const window = action.when;
      if (window !== "now" && window !== "today" && window !== "tomorrow" && window !== "later") {
        throw new CaseError(400, "Unknown time.");
      }
      const due = deadlineFor(window as Exclude<DueWindow, "done">);
      await sql("update tickets set sla_due = $2, updated_at = now() where id = $1", [ticketId, due]);
      await addEvent(ticketId, "when", `${staff.name} set ${ticket.code} for ${window}.`);
    } else if (action.action === "due") {
      const due = parseDue(action.due);
      if (!due) throw new CaseError(400, "That due date is not a real time.");
      await sql("update tickets set sla_due = $2, updated_at = now() where id = $1", [ticketId, due]);
      await addEvent(ticketId, "due", `${staff.name} set ${ticket.code} due ${berlinStamp(due)}.`);
    } else if (action.action === "step") {
      if (!action.stepId) throw new CaseError(400, "Missing step.");
      await sql("update ticket_steps set done = not done where id = $1 and ticket_id = $2", [action.stepId, ticketId]);
    } else if (action.action === "reply") {
      const body = action.body?.trim() ?? "";
      if (!body || body.length > 2000) throw new CaseError(400, "Write the reply first.");
      await addMessage(String(ticket.conversation_id), "host", staff.name, body, String(ticket.playbook_id));
      await sql(
        "update tickets set status = case when status in ('open', 'waiting_guest') then 'in_progress' else status end, owner_id = coalesce(owner_id, $2), updated_at = now() where id = $1",
        [ticketId, staff.id],
      );
      await addEvent(ticketId, "reply", `${staff.name} wrote to the guest.`);
    } else if (action.action === "outcome") {
      if (action.result !== "worked" && action.result !== "failed") throw new CaseError(400, "Say whether it worked.");
      const delta = action.result === "worked" ? 0.03 : -0.08;
      await sql(
        "update playbooks set confidence = least(0.98, greatest(0.4, confidence + $2)), times_corrected = times_corrected + 1 where id = $1",
        [ticket.playbook_id, delta],
      );
      const note = action.result === "worked"
        ? `${staff.name}: this approach worked on ${ticket.code}.`
        : `${staff.name}: this approach failed on ${ticket.code}.`;
      await remember(String(ticket.playbook_id), ticketId, "outcome", note, true, staff.name);
      await addEvent(ticketId, "learned", note);
    } else if (action.action === "teach") {
      const note = action.note?.trim() ?? "";
      const step = action.step?.trim() ?? "";
      if (note.length < 8 && step.length < 8 && !action.team) {
        throw new CaseError(400, "Write what the next case should remember.");
      }
      if (note.length > 500 || step.length > 280) throw new CaseError(400, "Keep the lesson short.");
      const playbookRows = await sql<Row>("select * from playbooks where id = $1", [ticket.playbook_id]);
      const playbook = materialize(playbookRows[0]);
      const learned = [...playbook.learned];
      if (note) {
        learned.push({
          id: crypto.randomUUID(),
          kind: action.shareWithGuests ? "tip" : "note",
          internal: !action.shareWithGuests,
          textEn: note,
          textDe: note,
          source: `${staff.name}, from ${ticket.code}`,
          at: new Date().toISOString(),
        });
      }
      const steps = step ? [...playbook.steps, step] : playbook.steps;
      let team = playbook.team;
      let corrected = 0;
      if (action.team && TEAMS.has(action.team) && action.team !== playbook.team) {
        team = action.team as Team;
        corrected = 1;
      }
      if (learned.length > 40) learned.splice(0, learned.length - 40);
      await sql(
        `update playbooks set learned = $2::jsonb, steps = $3::jsonb, team = $4,
          times_corrected = times_corrected + $5,
          confidence = least(0.98, greatest(0.4, confidence - $6))
         where id = $1`,
        [
          playbook.id,
          JSON.stringify(learned),
          JSON.stringify(steps),
          team,
          corrected || (note || step ? 1 : 0),
          corrected ? 0.02 : 0,
        ],
      );
      if (step) {
        const count = await sql<{ c: number }>("select count(*)::int as c from ticket_steps where ticket_id = $1", [ticketId]);
        await sql(
          "insert into ticket_steps (id, ticket_id, position, text, done, learned) values ($1,$2,$3,$4,false,true)",
          [crypto.randomUUID(), ticketId, Number(count[0]?.c ?? 0), step],
        );
      }
      const lesson = note || step || `Next time this goes to ${labelTeam(team)}.`;
      await remember(playbook.id, ticketId, action.shareWithGuests ? "tip" : "note", lesson, !action.shareWithGuests, staff.name);
      await addEvent(
        ticketId,
        "learned",
        action.shareWithGuests
          ? `${staff.name} taught the ${playbook.title} playbook. The next guest will hear it.`
          : `${staff.name} taught the ${playbook.title} playbook. The desk will see it next time.`,
      );
    } else {
      throw new CaseError(400, "Unknown action.");
    }
    await touch();
    return deskSnapshot();
  });
}

async function remember(
  playbookId: string,
  ticketId: string,
  kind: string,
  note: string,
  internal: boolean,
  source: string,
) {
  await sql("insert into learnings (id, playbook_id, ticket_id, kind, note) values ($1,$2,$3,$4,$5)", [
    crypto.randomUUID(),
    playbookId,
    ticketId,
    kind,
    note,
  ]);
  void internal;
  void source;
}

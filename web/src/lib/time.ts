export function berlinDate(offset = 0) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Berlin",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
  const [year, month, day] = parts.split("-").map(Number);
  const utc = new Date(Date.UTC(year, month - 1, day + offset));
  return utc.toISOString().slice(0, 10);
}

export function berlinHour() {
  const hour = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Berlin",
    hour: "2-digit",
    hourCycle: "h23",
  }).format(new Date());
  return Number(hour);
}

export function prettyDate(iso: string, lang: "en" | "de" = "en") {
  const [year, month, day] = iso.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return new Intl.DateTimeFormat(lang === "de" ? "de-DE" : "en-GB", {
    weekday: "long",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  }).format(date);
}

export function berlinStamp(value: string | Date) {
  const date = value instanceof Date ? value : new Date(value);
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Berlin",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export type DueWindow = "now" | "today" | "tomorrow" | "later" | "done";

export function dueWindow(slaDue: string | null, status: string): DueWindow {
  if (status === "resolved") return "done";
  if (!slaDue) return "later";
  const due = new Date(slaDue).getTime();
  if (Number.isNaN(due)) return "later";
  if (due - Date.now() <= 60 * 60 * 1000) return "now";
  const dueDay = berlinDay(due);
  if (dueDay === berlinDate(0)) return "today";
  if (dueDay === berlinDate(1)) return "tomorrow";
  return "later";
}

export function deadlineFor(window: Exclude<DueWindow, "done">) {
  if (window === "now") return new Date(Date.now() + 45 * 60 * 1000).toISOString();
  if (window === "later") return new Date(Date.now() + 3 * 24 * 60 * 60 * 1000).toISOString();
  if (window === "tomorrow") return berlinClock(1, 11, 0);
  const evening = new Date(berlinClock(0, 20, 0)).getTime();
  if (evening - Date.now() > 70 * 60 * 1000) return new Date(evening).toISOString();
  return new Date(Date.now() + 90 * 60 * 1000).toISOString();
}

function berlinDay(ms: number) {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Berlin",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(ms));
}

export function notionDate(value: string | Date | null) {
  if (!value) return "";
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "Europe/Berlin",
    month: "long",
    day: "numeric",
    year: "numeric",
  }).format(date);
}

export function notionTime(value: string | Date | null) {
  if (!value) return "";
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Berlin",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(date);
}

export function berlinInputValue(value: string | Date | null) {
  if (!value) return "";
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Berlin",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(date);
  const pick = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
  return `${pick("year")}-${pick("month")}-${pick("day")}T${pick("hour")}:${pick("minute")}`;
}

export function fromBerlinInput(value: string) {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const hour = Number(match[4]);
  const minute = Number(match[5]);
  if (month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59) return null;
  const instant = new Date(wallClock(year, month, day, hour, minute));
  return Number.isNaN(instant.getTime()) ? null : instant.toISOString();
}

function berlinClock(dayOffset: number, hour: number, minute: number) {
  const [year, month, day] = berlinDate(dayOffset).split("-").map(Number);
  return wallClock(year, month, day, hour, minute);
}

function wallClock(year: number, month: number, day: number, hour: number, minute: number) {
  const guess = Date.UTC(year, month - 1, day, hour, minute);
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Berlin",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(guess));
  const num = (type: string) => Number(parts.find((part) => part.type === type)?.value);
  const wanted = Date.UTC(year, month - 1, day, hour, minute);
  const shown = Date.UTC(num("year"), num("month") - 1, num("day"), num("hour"), num("minute"));
  return new Date(guess - (shown - wanted)).toISOString();
}

export function nightsBetween(checkIn: string, checkOut: string) {
  const [ay, am, ad] = checkIn.split("-").map(Number);
  const [by, bm, bd] = checkOut.split("-").map(Number);
  const a = Date.UTC(ay, am - 1, ad);
  const b = Date.UTC(by, bm - 1, bd);
  return Math.max(1, Math.round((b - a) / 86_400_000));
}

import { DUE_LABEL, TEAM_LABEL } from "@/lib/labels";
import { berlinDate, berlinStamp, dueWindow, prettyDate } from "@/lib/time";
import type { EmployeeBrief, Fact } from "@/lib/types";

export type BriefSource = {
  playbookId: string;
  guestUpdate: string;
  team: string;
  status: string;
  slaDue: string | null;
  facts: Fact[];
  guestWords: string;
  stay: {
    guest: string;
    language: string;
    channel: string;
    checkIn: string;
    checkOut: string;
    guests: number;
    status: string;
    unitName: string;
    city: string;
    district: string;
    address: string;
  };
  accessNotes: string;
  heatingNotes: string;
  boiler: string;
  quietHours: string;
  cleanliness: number;
  lastMaintenance: string;
};

const SKIP = new Set(["Guest", "Stay", "Apartment", "Money", "Playbook"]);

export function employeeBrief(source: BriefSource): EmployeeBrief | null {
  if (source.status !== "open" && source.status !== "in_progress") return null;
  return {
    debrief: prose(source),
    points: pointsFor(source),
    gaps: gapsFor(source),
  };
}

function prose(source: BriefSource) {
  const id = source.playbookId;
  if (id === "access") return accessBrief(source);
  if (id === "supplies") return suppliesBrief(source);
  if (id === "heating") return heatingBrief(source);
  if (id === "hot_water") return waterBrief(source);
  if (id === "dirty") return dirtyBrief(source);
  if (id === "appliance") return applianceBrief(source);
  if (id === "noise") return noiseBrief(source);
  if (id === "invoice") return invoiceBrief(source);
  if (id === "safety") return safetyBrief(source);
  if (id === "wifi") return wifiBrief(source);
  if (id === "early_checkin") return earlyBrief(source);
  if (id === "late_checkout") return lateBrief(source);
  return fallback(source);
}

function accessBrief(source: BriefSource) {
  const rain = /\bregen\b|\brain\b/i.test(source.guestWords);
  const locked = rain
    ? `${name(source)} is locked out of ${source.stay.unitName} and standing in the rain.`
    : `${name(source)} cannot get into ${source.stay.unitName}.`;
  const door = source.accessNotes.replace(/\.$/, "");
  const place = door
    ? `Use the ${door.charAt(0).toLowerCase()}${door.slice(1)}.`
    : "The keypad is not taking the code on file.";
  return [
    locked,
    place,
    "Sending the code again will not get them in.",
    `They speak ${languageName(source)} and are ${whereTheyAre(source)}.`,
    `Go to ${source.stay.address}, ${source.stay.city}.`,
    "They have already been told not to force the door, and that someone is coming.",
    owns(source),
  ].join(" ");
}

function suppliesBrief(source: BriefSource) {
  const drop = fact(source, "Drop") ?? "what they asked for";
  const item = drop.replace(/ by .*$/i, "");
  const promised = drop.match(/by .+$/i)?.[0] ?? "by 18:00";
  return [
    `${name(source)} asked for ${item} at ${source.stay.unitName}.`,
    `They were told it will be at the door ${promised}, and they do not need to be in.`,
    `Take it to ${source.stay.address}, ${source.stay.city}.`,
    speaks(source),
    owns(source),
  ].join(" ");
}

function heatingBrief(source: BriefSource) {
  return [
    `${name(source)} already tried the heating in ${source.stay.unitName} and it is still cold.`,
    "Do not send the guide again.",
    `Visit ${source.stay.address} before blaming the boiler (${source.boiler || "not on file"}).`,
    `${speaks(source)} They do not need to stay in.`,
    owns(source),
  ].join(" ");
}

function waterBrief(source: BriefSource) {
  return [
    `${name(source)} has no hot water at ${source.stay.unitName}, ${source.stay.address}.`,
    `The boiler is shared: ${source.boiler || "not on file"}. Last service ${source.lastMaintenance || "is not on file"}.`,
    "Start with the building, not a tutorial. Do not offer a hotel until someone gives a time.",
    `${speaks(source)}`,
    owns(source),
  ].join(" ");
}

function dirtyBrief(source: BriefSource) {
  return [
    `${name(source)} arrived to a dirty ${source.stay.unitName}.`,
    `Last cleanliness score was ${source.cleanliness} out of 5.`,
    "Do not mention money in the first reply. If it is not ready within an hour of 15:00, the goodwill on file is 20% of one night or a late checkout.",
    `${speaks(source)}`,
    owns(source),
  ].join(" ");
}

function applianceBrief(source: BriefSource) {
  const fault = fact(source, "Fault") ?? "An appliance";
  const workaround = fact(source, "Workaround told");
  return [
    `${fault} is down in ${source.stay.unitName}.`,
    workaround ? `They were already told: ${workaround}.` : "No workaround has been given.",
    "The repair stays on the apartment, because the next stay inherits it.",
    `${name(source)} is here ${prettyDate(source.stay.checkIn)} – ${prettyDate(source.stay.checkOut)}.`,
    `${speaks(source)}`,
    owns(source),
  ].join(" ");
}

function noiseBrief(source: BriefSource) {
  return [
    `Noise is still going for ${name(source)} in ${source.stay.unitName}.`,
    `Quiet hours are ${source.quietHours || "not on file"}.`,
    "Do not name any other guest. They do not have to knock.",
    `Go to ${source.stay.address}, ${source.stay.city}.`,
    `${speaks(source)}`,
    owns(source),
  ].join(" ");
}

function invoiceBrief(source: BriefSource) {
  const money = fact(source, "Breakdown");
  return [
    `${name(source)} is questioning a charge on a ${source.stay.channel} booking for ${source.stay.unitName}.`,
    money ? `On the reservation: ${money}.` : `On the reservation the total is separate from the nightly rate.`,
    "Do not promise a refund. Finance decides the number.",
    `${speaks(source)}`,
    owns(source),
  ].join(" ");
}

function safetyBrief(source: BriefSource) {
  const words = quote(source.guestWords);
  return [
    `${name(source)} reported a safety issue in ${source.stay.unitName}, ${source.stay.address}.`,
    words ? `Their words: ${words}` : "We do not have their own words.",
    "They must not try to fix it. A person decides whether they move.",
    "Maintenance owns the fault. The local team owns the guest.",
    `${speaks(source)}`,
    owns(source),
  ].join(" ");
}

function wifiBrief(source: BriefSource) {
  const hotspot = source.facts.some((item) => /hotspot/i.test(item.value)) || /hotspot/i.test(source.guestUpdate);
  return [
    `${name(source)} already has the Wi-Fi details for ${source.stay.unitName} and it is still dead.`,
    "This is no longer a password question. Do not send it again.",
    hotspot
      ? "A hotspot is in the lockbox, and they have been told."
      : "There is no spare hotspot. Do not invent one.",
    `${speaks(source)}`,
    owns(source),
  ].join(" ");
}

function earlyBrief(source: BriefSource) {
  return [
    `${name(source)} wants to arrive at ${source.stay.unitName} before 15:00.`,
    "Do not promise a time until cleaning confirms the apartment is empty.",
    "The earliest we offer is 13:00, never the morning.",
    `${speaks(source)}`,
    owns(source),
  ].join(" ");
}

function lateBrief(source: BriefSource) {
  return [
    `${name(source)} needs a handoff at ${source.stay.unitName} on ${prettyDate(source.stay.checkOut)}.`,
    "11:00 stays if the apartment turns over the same day. Offer a bag drop, not a discount.",
    `The address is ${source.stay.address}, ${source.stay.city}.`,
    `${speaks(source)}`,
    owns(source),
  ].join(" ");
}

function fallback(source: BriefSource) {
  const words = quote(source.guestWords);
  return [
    `${name(source)} needs a person at ${source.stay.unitName}, ${source.stay.address}, ${source.stay.city}.`,
    words ? `They wrote: ${words}` : "They have not written what is wrong.",
    told(source),
    `${speaks(source)}`,
    owns(source),
  ].join(" ");
}

function pointsFor(source: BriefSource) {
  const specific = source.facts.filter((item) => !SKIP.has(item.label));
  const points: Fact[] = [
    { label: "Guest", value: who(source) },
    { label: "Where", value: `${source.stay.unitName}, ${source.stay.address}, ${source.stay.district}, ${source.stay.city}` },
  ];
  if (source.guestWords.trim()) points.push({ label: "In their words", value: source.guestWords.trim() });
  if (source.playbookId === "access" && source.accessNotes) points.push({ label: "Door", value: source.accessNotes });
  if (source.playbookId === "heating" && source.heatingNotes) points.push({ label: "Heating note already sent", value: source.heatingNotes });
  if ((source.playbookId === "heating" || source.playbookId === "hot_water") && source.boiler) {
    points.push({ label: "Boiler", value: source.boiler });
  }
  if (source.playbookId === "noise" && source.quietHours) points.push({ label: "Quiet hours", value: source.quietHours });
  for (const item of specific) {
    if (points.some((point) => point.label === item.label)) continue;
    points.push(item);
  }
  if (source.guestUpdate.trim()) points.push({ label: "Already told", value: source.guestUpdate.trim() });
  points.push({ label: "Due", value: duePhrase(source).replace(/\.$/, "") });
  points.push({ label: "Who goes", value: TEAM_LABEL[source.team] ?? source.team });
  return points;
}

function gapsFor(source: BriefSource) {
  const gaps: string[] = [];
  if (!source.guestWords.trim()) gaps.push("We don't have their own words yet. Ask them what is wrong before you go.");
  if (!source.stay.address.trim()) gaps.push("The street address is missing.");
  if (source.playbookId === "access" && !fact(source, "Code on file") && !fact(source, "Code sent") && !fact(source, "Code")) {
    gaps.push("The door code is not on this case.");
  }
  if (source.playbookId === "access" && !source.accessNotes.trim()) gaps.push("We don't have which door to use.");
  if (source.playbookId === "noise" && !/\bdirection\b|\brichtung\b|\babove\b|\bbelow\b|\boben\b|\bunten\b|\bneben\b/i.test(source.guestWords)) {
    gaps.push("They have not said which direction the noise comes from.");
  }
  if (source.playbookId === "safety" && !/\bleft\b|\braus\b|\boutside\b|\bstill in\b/i.test(source.guestWords)) {
    gaps.push("We don't know if they are still inside.");
  }
  if (!source.slaDue) gaps.push("Nobody has set when this needs to be done.");
  return gaps;
}

function fact(source: BriefSource, label: string) {
  return source.facts.find((item) => item.label === label)?.value;
}

function name(source: BriefSource) {
  return source.stay.guest;
}

function languageName(source: BriefSource) {
  return source.stay.language === "de" ? "German" : "English";
}

function speaks(source: BriefSource) {
  return `They speak ${languageName(source)}.`;
}

function whereTheyAre(source: BriefSource) {
  if (source.stay.status === "in_house") return "in the apartment";
  if (source.stay.status === "arriving" && source.stay.checkIn === berlinDate(0)) return "arriving today";
  if (source.stay.status === "arriving") return `arriving ${prettyDate(source.stay.checkIn)}`;
  return source.stay.status.replaceAll("_", " ");
}

function who(source: BriefSource) {
  const people = source.stay.guests === 1 ? "1 guest" : `${source.stay.guests} guests`;
  return `${source.stay.guest}, ${languageName(source)}, ${people}, ${source.stay.channel}, ${whereTheyAre(source)}`;
}

function told(source: BriefSource) {
  if (!source.guestUpdate.trim()) return "Nothing has been promised yet.";
  return `They have already been told: ${source.guestUpdate.trim()}`;
}

function owns(source: BriefSource) {
  return `${TEAM_LABEL[source.team] ?? source.team} should go. Due ${duePhrase(source)}`;
}

function duePhrase(source: BriefSource) {
  if (!source.slaDue) return "no time set.";
  const window = DUE_LABEL[dueWindow(source.slaDue, source.status)] ?? "Later";
  return `${window.toLowerCase()}, by ${berlinStamp(source.slaDue)}.`;
}

function quote(text: string) {
  const clean = text.replace(/\s+/g, " ").trim();
  if (!clean) return "";
  const cut = clean.length > 220 ? `${clean.slice(0, 217).trim()}…` : clean;
  return `“${cut}”`;
}

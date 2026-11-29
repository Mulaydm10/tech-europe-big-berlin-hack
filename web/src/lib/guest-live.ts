// Talking to the live FixFlow engine from the guest widget.
// A session is a throwaway stay plus an HMAC guest token scoped to it: the browser never holds a
// key that can reach anybody else's conversation.
import { FIXFLOW_API } from "./fixflow";

export type LiveMessage = {
  id?: string;
  from: "guest" | "host";
  text: string;
  at?: string;
  by?: string;      // which agent wrote it
  tag?: string;
  image?: boolean;  // the guest attached a photo; what the AI read in it stays on our side
};

export type Session = {
  reservation_id: string;
  token: string;
  unit_name: string;
  guest_name: string;
};

export type LiveState = {
  version: number;
  reservation: { id: string; unit_name: string };
  messages: LiveMessage[];
  replies?: LiveMessage[];
};

const auth = (s: Session) => ({ Authorization: `Bearer ${s.token}`, "Content-Type": "application/json" });

/** Report what the browser saw, so a failure that never reaches the server is still traceable.
 *  Never send the token, the transcript or the audio: only names and numbers. */
export function trace(s: Session | null, event: string, data: Record<string, unknown> = {}): void {
  if (!s) return;
  void fetch(`${FIXFLOW_API}/api/widget/${s.reservation_id}/log`, {
    method: "POST",
    headers: auth(s),
    body: JSON.stringify({ event, data }),
    keepalive: true,
  }).catch(() => {});
}

export async function startSession(name: string, language: string): Promise<Session | null> {
  try {
    const r = await fetch(`${FIXFLOW_API}/api/widget/demo-session`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, language }),
      signal: AbortSignal.timeout(9000),
    });
    if (!r.ok) return null;
    return (await r.json()) as Session;
  } catch {
    return null; // engine unreachable: the widget falls back to the sample playbook
  }
}

export async function sendLive(
  s: Session,
  text: string,
  imageB64?: string | null,
): Promise<LiveState | null> {
  try {
    const r = await fetch(`${FIXFLOW_API}/api/widget/${s.reservation_id}/messages`, {
      method: "POST",
      headers: auth(s),
      body: JSON.stringify({ text, image_b64: imageB64 ?? null }),
      signal: AbortSignal.timeout(120000), // the agents may search, diagnose and route
    });
    if (!r.ok) return null;
    return (await r.json()) as LiveState;
  } catch {
    return null;
  }
}

export async function pollLive(s: Session, version: number): Promise<LiveState | null> {
  try {
    const r = await fetch(`${FIXFLOW_API}/api/widget/${s.reservation_id}?v=${version}`, {
      headers: auth(s),
      signal: AbortSignal.timeout(9000),
    });
    if (!r.ok) return null;
    const j = (await r.json()) as LiveState & { unchanged?: boolean };
    return j.unchanged ? null : j;
  } catch {
    return null;
  }
}

/** Arbio's own voice (Gradium). Returns null when it is not configured, so the caller can fall back. */
export async function speakLive(s: Session, text: string): Promise<HTMLAudioElement | null> {
  // falls back to the browser voice in the caller when this returns null
  try {
    const r = await fetch(`${FIXFLOW_API}/api/widget/${s.reservation_id}/tts`, {
      method: "POST",
      headers: auth(s),
      body: JSON.stringify({ text }),
      signal: AbortSignal.timeout(30000),
    });
    if (!r.ok) return null;
    const audio = new Audio(URL.createObjectURL(await r.blob()));
    await audio.play();
    return audio;
  } catch {
    return null;
  }
}

export type Heard = { text: string | null; outage: boolean };

export async function transcribeLive(s: Session, clip: Blob): Promise<Heard> {
  try {
    const r = await fetch(`${FIXFLOW_API}/api/widget/${s.reservation_id}/stt`, {
      method: "POST",
      headers: { Authorization: `Bearer ${s.token}`, "Content-Type": "application/octet-stream" },
      body: clip,
      signal: AbortSignal.timeout(30000),
    });
    if (r.status === 503) return { text: null, outage: true };   // our voice is down: use the browser's
    if (!r.ok) return { text: null, outage: false };
    return { text: ((await r.json()) as { text: string }).text, outage: false };
  } catch {
    return { text: null, outage: false };
  }
}

/** The browser's own dictation, used only when ours is unavailable. */
export function browserDictation(onText: (text: string) => void, onEnd: () => void): (() => void) | null {
  type Rec = { lang: string; start: () => void; stop: () => void;
    onresult: ((e: { results: { [i: number]: { [j: number]: { transcript: string } } } }) => void) | null;
    onerror: (() => void) | null; onend: (() => void) | null };
  const w = window as unknown as { SpeechRecognition?: new () => Rec; webkitSpeechRecognition?: new () => Rec };
  const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
  if (!Ctor) return null;
  const r = new Ctor();
  r.lang = "en-GB";
  r.onresult = (e) => onText(e.results[0]?.[0]?.transcript ?? "");
  r.onerror = onEnd;
  r.onend = onEnd;
  r.start();
  return () => r.stop();
}

export async function callMe(s: Session, phone: string): Promise<{ ok: boolean; error?: string }> {
  try {
    const r = await fetch(`${FIXFLOW_API}/api/widget/${s.reservation_id}/call`, {
      method: "POST",
      headers: auth(s),
      body: JSON.stringify({ phone }),
      signal: AbortSignal.timeout(45000),   // it waits for the line to ring before answering
    });
    const j = (await r.json().catch(() => ({}))) as { detail?: string; ok?: boolean; status?: string };
    // the engine waits for the network to actually ring before reporting success, so its
    // message is the true one: show it rather than a generic failure
    return r.ok ? { ok: true } : { ok: false, error: j.detail || "the call could not be placed" };
  } catch {
    return { ok: false, error: "the engine could not be reached" };
  }
}

export async function videoLink(s: Session): Promise<string | null> {
  try {
    const r = await fetch(`${FIXFLOW_API}/api/widget/${s.reservation_id}/video`, {
      method: "POST",
      headers: auth(s),
      signal: AbortSignal.timeout(20000),
    });
    if (!r.ok) return null;
    return ((await r.json()) as { url: string }).url;
  } catch {
    return null;
  }
}

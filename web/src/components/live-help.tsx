"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  callMe,
  pollLive,
  sendLive,
  speakLive,
  startSession,
  transcribeLive,
  videoLink,
  type LiveMessage,
  type Session,
} from "@/lib/guest-live";

const prompts = [
  ["Wi-Fi", "The wifi is not working in the flat."],
  ["Heating", "The heating is cold and there is a small child here."],
  ["Door", "I cannot get into the apartment."],
  ["Hot water", "There is no hot water this morning."],
  ["Dirty", "The flat was not clean when we arrived."],
  ["Late checkout", "Could I check out late tomorrow?"],
];

/** The agents write light markdown; render **bold** rather than showing the asterisks. */
function Rich({ text }: { text: string }) {
  return (
    <>
      {text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
        part.startsWith("**") && part.endsWith("**") && part.length > 4 ? (
          <strong key={i}>{part.slice(2, -2)}</strong>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </>
  );
}

const AGENT_LABEL: Record<string, string> = {
  concierge: "Concierge",
  dispatcher: "Dispatcher",
  vision: "Vision",
  watcher: "Watcher",
  worker: "Ticket worker",
};

export function LiveHelp({ onFallback }: { onFallback: () => void }) {
  const [session, setSession] = useState<Session | null>(null);
  const [msgs, setMsgs] = useState<LiveMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [voice, setVoice] = useState(false);
  const [rec, setRec] = useState(false);
  const [panel, setPanel] = useState<"none" | "call" | "video">("none");
  const [phone, setPhone] = useState("");
  const [video, setVideo] = useState<string | null>(null);
  const version = useRef(0);
  const scroller = useRef<HTMLDivElement>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const spoken = useRef("");

  // Exactly one session per mount. The parent's callback changes identity on every render, so it is
  // held in a ref: depending on it here would open a new stay each time and trip the rate limit.
  const fallback = useRef(onFallback);
  fallback.current = onFallback;
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    let alive = true;
    void (async () => {
      const s = await startSession("Guest", "en");
      if (!alive) return;
      if (s) setSession(s);
      else fallback.current();
    })();
    return () => {
      alive = false;
    };
  }, []);

  // the agents keep working after the reply: watcher updates, routing, interim help
  useEffect(() => {
    if (!session) return;
    const t = setInterval(async () => {
      const st = await pollLive(session, version.current);
      if (st) {
        version.current = st.version;
        setMsgs(st.messages);
      }
    }, 4000);
    return () => clearInterval(t);
  }, [session]);

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });
    const last = msgs.at(-1);
    if (voice && session && last?.from === "host" && last.text !== spoken.current) {
      spoken.current = last.text;
      void speakLive(session, last.text);
    }
  }, [msgs, voice, session]);

  const send = useCallback(
    async (text: string) => {
      const body = text.trim();
      if (!session || !body || busy) return;
      setBusy(true);
      setNote("");
      setDraft("");
      setMsgs((m) => [...m, { from: "guest", text: body }]);
      const st = await sendLive(session, body);
      if (st) {
        version.current = st.version;
        setMsgs(st.messages);
      } else {
        setNote("That did not get through. Try again, or use the sample stay.");
      }
      setBusy(false);
    },
    [session, busy],
  );

  async function dictate() {
    if (!session) return;
    if (rec) {
      recorder.current?.stop();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mr = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      mr.ondataavailable = (e) => chunks.push(e.data);
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        setRec(false);
        setNote("Listening…");
        const text = await transcribeLive(session, new Blob(chunks, { type: "audio/webm" }));
        setNote("");
        if (text) void send(text);
        else setNote("I could not make that out. Typing works too.");
      };
      recorder.current = mr;
      mr.start();
      setRec(true);
    } catch {
      setNote("No microphone available. Typing works too.");
    }
  }

  async function requestCall() {
    if (!session) return;
    setBusy(true);
    const r = await callMe(session, phone);
    setBusy(false);
    setNote(r.ok ? "Calling you now — pick up and talk to Mia." : `Not called: ${r.error}`);
    if (r.ok) setPanel("none");
  }

  async function requestVideo() {
    if (!session) return;
    setBusy(true);
    const url = await videoLink(session);
    setBusy(false);
    if (url) {
      setVideo(url);
      setPanel("video");
    } else setNote("Video is not available right now.");
  }

  return (
    <>
      <header className="flex items-start justify-between gap-3 border-b border-ink/10 px-4 py-4">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-[0.08em] text-quiet">
            {session ? `Live · ${session.unit_name}` : "Connecting to the agents…"}
          </p>
          <h2 className="mt-1 text-2xl leading-tight tracking-[-0.02em]">What do you need?</h2>
        </div>
        <span className="mt-1 inline-flex items-center gap-1.5 rounded-md bg-lime px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em]">
          <span className="size-1.5 rounded-full bg-ink" />
          AI
        </span>
      </header>

      <div className="flex gap-2 border-b border-ink/10 px-4 py-2.5">
        <button
          type="button"
          onClick={() => setPanel(panel === "call" ? "none" : "call")}
          className="rounded-lg bg-mist px-3 py-2 font-mono text-[11px] uppercase tracking-[0.08em] hover:bg-lime"
        >
          Call me
        </button>
        <button
          type="button"
          onClick={() => void requestVideo()}
          className="rounded-lg bg-mist px-3 py-2 font-mono text-[11px] uppercase tracking-[0.08em] hover:bg-lime"
        >
          Show them
        </button>
        <button
          type="button"
          onClick={() => setVoice((v) => !v)}
          className={`ml-auto rounded-lg px-3 py-2 font-mono text-[11px] uppercase tracking-[0.08em] ${voice ? "bg-lime" : "bg-mist hover:bg-lime"}`}
        >
          {voice ? "Voice on" : "Voice off"}
        </button>
      </div>

      {panel === "call" ? (
        <div className="border-b border-ink/10 bg-mist px-4 py-3">
          <p className="text-base leading-6">Your number, and the agents will phone you.</p>
          <div className="mt-2 flex gap-2">
            <input
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+49…"
              className="h-10 flex-1 rounded-xl bg-white px-3 text-base outline-none"
            />
            <button
              type="button"
              disabled={busy || phone.trim().length < 7}
              onClick={() => void requestCall()}
              className="h-10 rounded-xl bg-ink px-4 font-mono text-[11px] uppercase tracking-[0.08em] text-white disabled:opacity-40"
            >
              Call
            </button>
          </div>
        </div>
      ) : null}

      {panel === "video" && video ? (
        <div className="border-b border-ink/10 bg-mist px-4 py-3">
          <p className="text-base leading-6">Open the camera so the Vision agent can see the problem.</p>
          <a
            href={video}
            target="_blank"
            rel="noreferrer"
            className="mt-2 inline-flex h-10 items-center rounded-xl bg-ink px-4 font-mono text-[11px] uppercase tracking-[0.08em] text-white"
          >
            Start video
          </a>
        </div>
      ) : null}

      <div ref={scroller} className="flex-1 space-y-3 overflow-y-auto px-4 py-4">
        {!msgs.length ? (
          <p className="text-base leading-6 text-quiet">
            Tell us what is wrong. The agents read the apartment, the booking and Arbio&apos;s playbook before
            answering. If someone has to come, you will hear who and when, and never a time nobody has confirmed.
          </p>
        ) : null}
        {msgs.map((m, i) => (
          <div key={m.id ?? i} className={m.from === "guest" ? "flex justify-end" : "flex justify-start"}>
            <div
              className={
                m.from === "guest"
                  ? "max-w-[85%] rounded-2xl bg-ink px-3.5 py-2.5 text-base leading-6 text-white"
                  : "max-w-[85%] rounded-2xl bg-mist px-3.5 py-2.5 text-base leading-6"
              }
            >
              <p className={`mb-1 font-mono text-[10px] uppercase tracking-[0.08em] ${m.from === "guest" ? "text-white/60" : "text-quiet"}`}>
                {m.from === "guest" ? "You" : AGENT_LABEL[m.by ?? ""] ?? "Arbio"}
              </p>
              <Rich text={m.text} />
            </div>
          </div>
        ))}
        {busy ? (
          <p className="font-mono text-[11px] uppercase tracking-[0.08em] text-quiet">The agents are working…</p>
        ) : null}
        {note ? <p className="text-base leading-6 text-quiet">{note}</p> : null}
      </div>

      <div className="flex flex-wrap gap-2 px-4 py-2">
        {prompts.map(([label, text]) => (
          <button
            key={label}
            type="button"
            onClick={() => void send(text)}
            className="rounded-full bg-mist px-3 py-2 text-sm hover:bg-lime"
          >
            {label}
          </button>
        ))}
      </div>

      <form
        className="border-t border-ink/10 p-3"
        onSubmit={(e) => {
          e.preventDefault();
          void send(draft);
        }}
      >
        <div className="flex items-end gap-2">
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void send(draft);
              }
            }}
            rows={2}
            placeholder="What is going on?"
            className="min-h-12 flex-1 resize-none bg-transparent text-base leading-6 outline-none placeholder:text-ink/40"
          />
          <button
            type="submit"
            disabled={busy || !draft.trim() || !session}
            className="h-11 rounded-xl bg-ink px-4 text-base text-white disabled:opacity-40"
          >
            Send
          </button>
        </div>
        <div className="mt-2 flex items-center gap-4 font-mono text-[11px] uppercase tracking-[0.08em] text-quiet">
          <button type="button" onClick={() => void dictate()} className={rec ? "text-ink" : ""}>
            {rec ? "Stop and send" : "Speak"}
          </button>
          <button type="button" onClick={onFallback}>
            Sample stay
          </button>
        </div>
      </form>
    </>
  );
}

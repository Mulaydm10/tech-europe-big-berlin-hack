"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  callMe,
  pollLive,
  sendLive,
  speakLive,
  startSession,
  transcribeLive,
  browserDictation,
  trace,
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

/** Gradium transcribes WAV, browsers record WebM/Opus: decode and re-encode before sending. */
async function toWav(clip: Blob): Promise<Blob> {
  const ctx = new AudioContext({ sampleRate: 16000 });
  const decoded = await ctx.decodeAudioData(await clip.arrayBuffer());
  const pcm = decoded.getChannelData(0);
  const rate = decoded.sampleRate;
  const buffer = new ArrayBuffer(44 + pcm.length * 2);
  const view = new DataView(buffer);
  const text = (at: number, value: string) => {
    for (let i = 0; i < value.length; i += 1) view.setUint8(at + i, value.charCodeAt(i));
  };
  text(0, "RIFF");
  view.setUint32(4, 36 + pcm.length * 2, true);
  text(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);          // PCM
  view.setUint16(22, 1, true);          // mono
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, pcm.length * 2, true);
  for (let i = 0; i < pcm.length; i += 1) {
    const sample = Math.max(-1, Math.min(1, pcm[i]));
    view.setInt16(44 + i * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
  }
  void ctx.close();
  return new Blob([buffer], { type: "audio/wav" });
}

const MAX_EDGE = 1280;        // the Vision agent does not need more, and the payload stays small

/** A picture the Vision agent can read: downscaled, JPEG, base64 without the data: prefix. */
async function toFrame(file: File): Promise<string> {
  const bitmap = file.type.startsWith("video/")
    ? await frameFromVideo(file)
    : await createImageBitmap(file);
  const scale = Math.min(1, MAX_EDGE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/jpeg", 0.82).split(",")[1];
}

/** Videos are sampled: the agents read a frame, so take one a little way in rather than black frame 0. */
function frameFromVideo(file: File): Promise<ImageBitmap> {
  return new Promise((resolve, reject) => {
    const video = document.createElement("video");
    video.preload = "metadata";
    video.muted = true;
    video.src = URL.createObjectURL(file);
    video.onloadedmetadata = () => {
      video.currentTime = Math.min(1, (video.duration || 2) / 3);
    };
    video.onseeked = () => {
      createImageBitmap(video).then(resolve, reject);
      URL.revokeObjectURL(video.src);
    };
    video.onerror = () => reject(new Error("could not read that video"));
  });
}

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
  const [attach, setAttach] = useState<{ b64: string; preview: string; kind: string } | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const version = useRef(0);
  const scroller = useRef<HTMLDivElement>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const stopBrowser = useRef<(() => void) | null>(null);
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
      void speakLive(session, last.text).then((played) => {
        if (played || !window.speechSynthesis) return;
        const u = new SpeechSynthesisUtterance(last.text.replace(/\*\*/g, ""));
        u.lang = "en-GB";
        window.speechSynthesis.speak(u);          // our voice is down; the browser still reads it
      });
    }
  }, [msgs, voice, session]);

  const send = useCallback(
    async (text: string) => {
      const body = text.trim();
      if (!session || (!body && !attach) || busy) return;
      const picture = attach;
      setBusy(true);
      setNote("");
      setDraft("");
      setAttach(null);
      setMsgs((m) => [...m, { from: "guest", text: body || (picture ? "(sent a photo)" : "") }]);
      trace(session, "send", { chars: body.length, withPhoto: !!picture });
      const st = await sendLive(session, body || "Here is a photo of the problem.", picture?.b64);
      trace(session, st ? "send_ok" : "send_failed", { messages: st?.messages.length ?? 0 });
      if (st) {
        version.current = st.version;
        setMsgs(st.messages);
      } else {
        setNote("That did not get through. Try again, or use the sample stay.");
      }
      setBusy(false);
    },
    [session, busy, attach],
  );

  function startBrowserDictation() {
    if (!session) return;
    const stop = browserDictation(
      (text) => {
        if (text) void send(text);
      },
      () => setRec(false),
    );
    if (!stop) {
      setNote("Dictation is not available in this browser. Typing works too.");
      setRec(false);
      return;
    }
    trace(session, "mic_browser_fallback");
    stopBrowser.current = stop;
    setRec(true);
  }

  async function dictate() {
    if (!session) return;
    if (rec) {
      trace(session, "mic_stop_pressed");
      if (stopBrowser.current) {
        stopBrowser.current();
        stopBrowser.current = null;
        setRec(false);
      } else {
        recorder.current?.stop();
      }
      return;
    }
    // getUserMedia only exists on a secure origin; on plain http it is undefined, not an error
    if (!navigator.mediaDevices?.getUserMedia) {
      trace(session, "mic_unavailable", { secure: window.isSecureContext, origin: location.protocol });
      setNote(
        window.isSecureContext
          ? "This browser will not give access to a microphone. Typing works too."
          : "The microphone needs a secure (https) page. Typing works too.",
      );
      return;
    }
    try {
      trace(session, "mic_requesting");
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = ["audio/webm", "audio/mp4", "audio/ogg"].find((m) => MediaRecorder.isTypeSupported(m));
      const mr = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      trace(session, "mic_started", { mime: mr.mimeType || "default" });
      const chunks: Blob[] = [];
      mr.ondataavailable = (e) => chunks.push(e.data);
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        setRec(false);
        const clip = new Blob(chunks, { type: mr.mimeType || "audio/webm" });
        trace(session, "mic_recorded", { bytes: clip.size, type: clip.type, chunks: chunks.length });
        if (clip.size < 1200) {
          setNote("That was too short to hear. Hold the button while you speak.");
          return;
        }
        setNote("Transcribing…");
        try {
          const wav = await toWav(clip);
          trace(session, "mic_converted", { wavBytes: wav.size });
          const heard = await transcribeLive(session, wav);
          trace(session, "mic_transcribed", {
            words: heard.text ? heard.text.split(/\s+/).length : 0,
            empty: !heard.text,
            outage: heard.outage,
          });
          setNote("");
          if (heard.text) {
            void send(heard.text);
          } else if (heard.outage) {
            setNote("Using your browser's dictation — speak again.");
            startBrowserDictation();
          } else {
            setNote("I could not make that out. Typing works too.");
          }
        } catch (err) {
          const why = err instanceof Error ? err.name : "unknown";
          trace(session, "mic_failed", { stage: "convert_or_send", why });
          setNote("That recording could not be read. Typing works too.");
        }
      };
      recorder.current = mr;
      mr.start();
      setRec(true);
    } catch (err) {
      const why = err instanceof Error ? err.name : "unknown";
      trace(session, "mic_denied", { why });
      setNote(
        why === "NotAllowedError"
          ? "The microphone was blocked. Allow it in the address bar, then try again."
          : "No microphone available. Typing works too.",
      );
    }
  }

  async function pickFile(file: File | undefined) {
    if (!file) return;
    if (file.size > 40 * 1024 * 1024) {
      setNote("That file is too big. Anything under 40 MB works.");
      return;
    }
    setNote(file.type.startsWith("video/") ? "Taking a frame from the video…" : "");
    try {
      trace(session, "attach_picked", { kind: file.type, kb: Math.round(file.size / 1024) });
      const b64 = await toFrame(file);
      setAttach({ b64, preview: `data:image/jpeg;base64,${b64}`, kind: file.type });
      setNote("");
    } catch {
      setNote("I could not read that file. A photo works best.");
    }
  }

  async function requestCall() {
    if (!session) return;
    setBusy(true);
    setNote("Dialling…");
    trace(session, "call_requested");
    const r = await callMe(session, phone);
    setBusy(false);
    trace(session, r.ok ? "call_ringing" : "call_failed");
    setNote(r.ok ? "Your phone is ringing — pick up and talk to Mia." : r.error || "The call did not go through.");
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
              {m.image ? (
                <span className="mt-1 flex items-center gap-1 font-mono text-[10px] uppercase tracking-[0.08em] opacity-70">
                  <svg viewBox="0 0 24 24" className="size-3" fill="none" stroke="currentColor" strokeWidth="2">
                    <rect x="3" y="6" width="18" height="14" rx="2" />
                    <circle cx="12" cy="13" r="3.2" />
                  </svg>
                  photo sent
                </span>
              ) : null}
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

      {attach ? (
        <div className="mx-4 mb-1 flex items-center gap-3 rounded-xl bg-mist p-2">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={attach.preview} alt="What you are sending" className="h-14 w-14 rounded-lg object-cover" />
          <p className="flex-1 text-base leading-5">
            {attach.kind.startsWith("video/") ? "A frame from your video" : "Photo"} goes to the Vision agent.
          </p>
          <button
            type="button"
            onClick={() => setAttach(null)}
            className="rounded-lg bg-white px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em]"
          >
            Remove
          </button>
        </div>
      ) : null}

      <form
        className="border-t border-ink/10 p-3"
        onSubmit={(e) => {
          e.preventDefault();
          void send(draft);
        }}
      >
        <div className="flex items-end gap-2">
          <input
            ref={picker}
            type="file"
            accept="image/*,video/*"
            className="hidden"
            onChange={(e) => {
              void pickFile(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            onClick={() => picker.current?.click()}
            title="Add a photo or a video"
            aria-label="Add a photo or a video"
            className="grid size-11 shrink-0 place-items-center rounded-xl bg-mist text-xl hover:bg-lime"
          >
            +
          </button>
          <button
            type="button"
            onClick={() => void dictate()}
            title={rec ? "Stop and send" : "Speak instead of typing"}
            aria-label={rec ? "Stop recording and send" : "Speak instead of typing"}
            className={`grid size-11 shrink-0 place-items-center rounded-xl text-lg ${rec ? "bg-lime" : "bg-mist hover:bg-lime"}`}
          >
            {rec ? (
              <span className="size-3 rounded-[3px] bg-ink" />
            ) : (
              <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
                <rect x="9" y="3" width="6" height="11" rx="3" />
                <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
              </svg>
            )}
          </button>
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
            disabled={busy || (!draft.trim() && !attach) || !session}
            className="h-11 rounded-xl bg-ink px-4 text-base text-white disabled:opacity-40"
          >
            Send
          </button>
        </div>
        <div className="mt-2 flex items-center gap-4 font-mono text-[11px] uppercase tracking-[0.08em] text-quiet">
          <span>{rec ? "Recording — press the square to send" : "Speak, attach a photo, or type"}</span>
          <button type="button" onClick={onFallback}>
            Sample stay
          </button>
        </div>
      </form>
    </>
  );
}

"use client";

import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { LiveHelp } from "@/components/live-help";
import type { GuestSnapshot } from "@/lib/types";
import { prettyDate } from "@/lib/time";

type SpeechResult = {
  results: { [index: number]: { [index: number]: { transcript: string } } };
};

type SpeechRec = {
  lang: string;
  start: () => void;
  stop: () => void;
  onresult: ((event: SpeechResult) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
};

declare global {
  interface Window {
    SpeechRecognition?: new () => SpeechRec;
    webkitSpeechRecognition?: new () => SpeechRec;
  }
}

const prompts = [
  ["Wi-Fi", "What's the wifi password?"],
  ["Door", "How do I get in?"],
  ["Heating", "The heating is cold."],
  ["Water", "There's no hot water."],
  ["Towels", "Could we get two extra towels?"],
  ["Checkout", "Can I check out late?"],
];

function speak(text: string, language: string) {
  if (typeof window === "undefined" || !window.speechSynthesis) return;
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = language === "de" ? "de-DE" : "en-GB";
  window.speechSynthesis.speak(utterance);
}

export function HelpWidget() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  // A QR on the table should land somebody IN the conversation, not next to a button they have
  // to find. ?chat=1 (or #chat) opens the panel on arrival. Read from window rather than
  // useSearchParams so the page needs no Suspense boundary.
  useEffect(() => {
    if (typeof window === "undefined") return;
    const wants = new URLSearchParams(window.location.search).get("chat") === "1"
      || window.location.hash === "#chat";
    if (wants) setOpen(true);
  }, []);
  const [stayId, setStayId] = useState("lena");
  const [data, setData] = useState<GuestSnapshot | null>(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [voice, setVoice] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceNote, setVoiceNote] = useState("");
  // The button leads with the live agents; the sample playbook is the fallback when the engine
  // is not reachable, or when the visitor asks for it.
  const [mode, setMode] = useState<"live" | "sample">("live");
  const scroller = useRef<HTMLDivElement>(null);
  const spoken = useRef<string>("");

  const load = useCallback(async (id: string) => {
    const response = await fetch(`/api/guest?stay=${encodeURIComponent(id)}`);
    const json = (await response.json()) as GuestSnapshot & { error?: string };
    if (!response.ok) throw new Error(json.error || "Could not open the stay.");
    setData(json);
    setError("");
    return json;
  }, []);

  useEffect(() => {
    const stored = window.sessionStorage.getItem("arbio-stay");
    const params = new URLSearchParams(window.location.search);
    const initial = params.get("stay") || stored || "lena";
    queueMicrotask(() => {
      setStayId(initial);
      if (params.get("help") === "1") setOpen(true);
      void load(initial).catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not open the stay.");
      });
    });
  }, [load, pathname]);

  useEffect(() => {
    const onOpen = (event: Event) => {
      const detail = (event as CustomEvent<{ stay?: string }>).detail;
      if (detail?.stay) {
        setStayId(detail.stay);
        window.sessionStorage.setItem("arbio-stay", detail.stay);
        void load(detail.stay);
      }
      setOpen(true);
    };
    const onStay = (event: Event) => {
      const next = (event as CustomEvent<string>).detail;
      if (typeof next !== "string" || !next) return;
      setStayId(next);
      window.sessionStorage.setItem("arbio-stay", next);
      void load(next);
    };
    window.addEventListener("open-help", onOpen);
    window.addEventListener("stay-changed", onStay);
    return () => {
      window.removeEventListener("open-help", onOpen);
      window.removeEventListener("stay-changed", onStay);
    };
  }, [load]);

  useEffect(() => {
    if (!open) return;
    const timer = window.setInterval(() => {
      void load(stayId).catch(() => undefined);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [open, stayId, load]);

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, [data?.active?.messages.length, open]);

  useEffect(() => {
    const last = data?.active?.messages.at(-1);
    if (!voice || !last || last.role === "guest" || last.id === spoken.current) return;
    spoken.current = last.id;
    const german = /[äöüÄÖÜß]|(?:^|\s)(der|die|das|nicht|und|ist)\b/.test(last.body);
    speak(last.body, german ? "de" : "en");
  }, [data, voice]);

  if (pathname.startsWith("/desk")) return null;

  async function send(text: string) {
    const body = text.trim();
    if (!body || sending) return;
    setSending(true);
    setError("");
    setDraft("");
    try {
      const response = await fetch("/api/guest", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ stay: stayId, text: body }),
      });
      const json = (await response.json()) as GuestSnapshot & { error?: string };
      if (!response.ok) throw new Error(json.error || "Message did not send.");
      setData(json);
    } catch (reason) {
      setDraft(body);
      setError(reason instanceof Error ? reason.message : "Message did not send.");
    } finally {
      setSending(false);
    }
  }

  function listen() {
    const Ctor = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Ctor) {
      setVoiceNote("This browser has no dictation. Typing still works.");
      return;
    }
    const recognition = new Ctor();
    recognition.lang = "en-GB";
    recognition.onresult = (event) => {
      const transcript = event.results[0]?.[0]?.transcript ?? "";
      setDraft(transcript);
      setListening(false);
    };
    recognition.onerror = () => setListening(false);
    recognition.onend = () => setListening(false);
    setListening(true);
    setVoiceNote("");
    recognition.start();
  }

  const active = data?.active;
  const care = active?.care;
  const last = active?.messages.at(-1);

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        className="fixed right-4 bottom-4 z-50 flex h-12 items-center gap-2 rounded-full bg-ink px-5 text-base text-white focus-visible:ring-2 focus-visible:ring-lime lg:right-6 lg:bottom-6"
        aria-expanded={open}
      >
        <span className={`size-2 rounded-full bg-lime ${care?.tone === "moving" ? "animate-pulse" : ""}`} />
        {open ? "Close" : "Help"}
      </button>
      {open ? (
        <section
          className="fixed inset-0 z-50 flex flex-col bg-white sm:inset-auto sm:right-6 sm:bottom-20 sm:h-[min(720px,calc(100dvh-7rem))] sm:w-[400px] sm:overflow-hidden sm:rounded-3xl sm:border sm:border-ink/10"
          aria-label="Help"
        >
          {mode === "live" ? (
            <LiveHelp onFallback={() => setMode("sample")} />
          ) : (
          <>
          <header className="flex items-start justify-between gap-3 border-b border-ink/10 px-4 py-4">
            <div>
              <p className="text-sm text-quiet">Sample stay</p>
              <h2 className="mt-1 text-2xl leading-tight tracking-[-0.02em]">What do you need?</h2>
            </div>
            <button type="button" className="rounded-xl bg-mist px-3 py-2 text-sm sm:hidden" onClick={() => setOpen(false)}>
              Close
            </button>
          </header>
          <label className="border-b border-ink/10 px-4 py-3">
            <span className="text-sm text-quiet">This stay</span>
            <select
              className="mt-1 w-full bg-transparent text-base outline-none"
              value={stayId}
              onChange={(event) => {
                const next = event.target.value;
                setStayId(next);
                window.sessionStorage.setItem("arbio-stay", next);
                window.dispatchEvent(new CustomEvent("stay-changed", { detail: next }));
                void load(next);
              }}
            >
              {data?.stays.map((stay) => (
                <option key={stay.id} value={stay.id}>
                  {stay.guest} · {stay.unitName}, {stay.city}
                </option>
              ))}
            </select>
          </label>
          {active ? (
            <p className="border-b border-ink/10 px-4 py-3 text-base leading-6 text-quiet">
              {active.unitName}, {active.address}. {prettyDate(active.checkIn)} to {prettyDate(active.checkOut)}.
            </p>
          ) : null}
          <div ref={scroller} className="flex-1 space-y-3 overflow-y-auto px-4 py-4">
            {!active?.messages.length ? (
              <p className="text-base leading-6 text-quiet">
                Tell us what is wrong. If the apartment record can settle it, it will. If someone has to come, you will hear that here.
              </p>
            ) : null}
            {active?.messages.map((message) => (
              <div key={message.id} className={message.role === "guest" ? "flex justify-end" : "flex justify-start"}>
                <div className={message.role === "guest" ? "max-w-[85%] rounded-2xl bg-ink px-3.5 py-2.5 text-base leading-6 text-white" : "max-w-[85%] rounded-2xl bg-mist px-3.5 py-2.5 text-base leading-6"}>
                  <p className={`mb-1 text-sm ${message.role === "guest" ? "text-white/70" : "text-quiet"}`}>
                    {message.role === "guest" ? "You" : message.author}
                  </p>
                  {message.body}
                </div>
              </div>
            ))}
            {care && last?.body !== care.detail ? (
              <div className="rounded-2xl border border-ink/10 px-3 py-3">
                <p className="text-sm text-quiet">
                  {care.tone === "done" ? "Settled" : care.tone === "quiet" ? "Waiting on you" : "Someone is on it"}
                </p>
                <p className="mt-1 text-base leading-6">{care.detail}</p>
              </div>
            ) : null}
            {error ? <p className="text-sm text-ink">{error}</p> : null}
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
            onSubmit={(event) => {
              event.preventDefault();
              void send(draft);
            }}
          >
            <div className="flex items-end gap-2">
              <textarea
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void send(draft);
                  }
                }}
                rows={2}
                placeholder="What is going on?"
                className="min-h-12 flex-1 resize-none bg-transparent text-base leading-6 outline-none placeholder:text-ink/40"
              />
              <button type="submit" disabled={sending || !draft.trim()} className="h-11 rounded-xl bg-ink px-4 text-base text-white disabled:opacity-40">
                Send
              </button>
            </div>
            <div className="mt-2 flex items-center gap-4 text-sm text-quiet">
              <button type="button" onClick={() => setVoice((value) => !value)} className={voice ? "text-ink" : ""}>
                {voice ? "Voice on" : "Read replies"}
              </button>
              <button type="button" onClick={listen} className={listening ? "text-ink" : ""}>
                {listening ? "Listening" : "Dictate"}
              </button>
              {voiceNote ? <span className="normal-case tracking-normal">{voiceNote}</span> : null}
              <button type="button" className="ml-auto" onClick={() => setMode("live")}>
                Live agents
              </button>
            </div>
          </form>
          </>
          )}
        </section>
      ) : null}
    </>
  );
}

export function OpenHelp({
  children,
  className,
  stay,
}: {
  children: ReactNode;
  className?: string;
  stay?: string;
}) {
  return (
    <button
      type="button"
      className={className}
      onClick={() => window.dispatchEvent(new CustomEvent("open-help", { detail: { stay } }))}
    >
      {children}
    </button>
  );
}

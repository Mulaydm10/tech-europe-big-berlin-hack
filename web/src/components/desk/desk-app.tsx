"use client";

import Link from "next/link";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Logo } from "@/components/logo";
import { DUE_LABEL, DUE_ORDER, SCOPE_LABEL, SOLVABLE_LABEL, TEAM_LABEL, URGENCY_LABEL, URGENCY_RANK } from "@/lib/labels";
import { berlinInputValue, berlinStamp, dueWindow, fromBerlinInput, notionDate, notionTime } from "@/lib/time";
import type { DeskSnapshot, Ticket } from "@/lib/types";

type Mode = "cases" | "playbook";
type Screen = "dashboard" | "case";
type WorkStatus = "pending" | "progress" | "done";

const WORK_STATUS: { id: WorkStatus; label: string; stored: string }[] = [
  { id: "pending", label: "Pending", stored: "open" },
  { id: "progress", label: "In progress", stored: "in_progress" },
  { id: "done", label: "Done", stored: "resolved" },
];

const demo = [
  "Lena asks for the Wi-Fi. It closes itself.",
  "Elias says it is still cold. It becomes a maintenance case, and nobody has it yet.",
  "Mara writes, then Henrik. One case for the whole building.",
  "Save a heating lesson, tick that the next guest hears it, then ask Lena.",
  "Jonas is locked out in Vienna. The keypad is dead. Take it, then tell him when someone is at the door.",
];

function workStatus(status: string): WorkStatus {
  if (status === "resolved") return "done";
  if (status === "in_progress") return "progress";
  return "pending";
}

function matches(
  ticket: Ticket,
  filters: { status: string; urgency: string; due: string; needsOnly: boolean },
) {
  if (filters.needsOnly && !needsSomeone(ticket)) return false;
  if (filters.urgency !== "any" && ticket.urgency !== filters.urgency) return false;
  if (filters.due !== "any" && dueWindow(ticket.slaDue, ticket.status) !== filters.due) return false;
  const work = workStatus(ticket.status);
  if (filters.status === "active") return work !== "done";
  if (filters.status === "all") return true;
  return work === filters.status;
}

function cap(value: string) {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function firstName(name: string) {
  return name.split(" ")[0] || name;
}

function readableLines(text: string) {
  const lines = text
    .split(/(?<=[.!?])\s+/)
    .map((line) => line.trim())
    .filter(Boolean);
  return lines.length ? lines : [text];
}

function urgencyClass(urgency: string) {
  if (urgency === "urgent") return "bg-ink text-white";
  if (urgency === "high") return "bg-lime text-ink";
  return "bg-white text-quiet ring-1 ring-ink/10";
}

function whenClass(window: string) {
  if (window === "now") return "bg-ink text-white";
  if (window === "today") return "bg-lime text-ink";
  return "bg-white text-quiet ring-1 ring-ink/10";
}

function statusClass(work: WorkStatus) {
  if (work === "progress") return "bg-lime text-ink";
  if (work === "done") return "bg-mist text-quiet";
  return "bg-white text-ink ring-1 ring-ink/10";
}

function needsSomeone(ticket: Ticket) {
  return !ticket.owner && ticket.status !== "resolved" && ticket.handledBy === "person";
}

function statusOf(ticket: Ticket) {
  if (ticket.status === "resolved") {
    return { label: "Done", hint: "The guest already has the outcome." };
  }
  if (ticket.status === "waiting_guest") {
    return {
      label: "Waiting on the guest",
      hint: "They have a guide. Send a follow-up only if you need something back.",
    };
  }
  if (ticket.handledBy === "ai") {
    return {
      label: "Team is on the way",
      hint: "The guest has been told. Someone still has to show up.",
    };
  }
  if (!ticket.owner) {
    return { label: "Needs someone", hint: "Nobody has taken this yet. Take it, then work the steps." };
  }
  return {
    label: `${firstName(ticket.owner.name)} has it`,
    hint: `${ticket.owner.name} is looking after this.`,
  };
}

export function DeskApp() {
  const [data, setData] = useState<DeskSnapshot | null>(null);
  const [error, setError] = useState("");
  const [statusFilter, setStatusFilter] = useState("active");
  const [urgencyFilter, setUrgencyFilter] = useState("any");
  const [urgencyOrder, setUrgencyOrder] = useState("grouped");
  const [dueFilter, setDueFilter] = useState("any");
  const [needsOnly, setNeedsOnly] = useState(false);
  const [mode, setMode] = useState<Mode>("cases");
  const [screen, setScreen] = useState<Screen>("dashboard");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [staffId, setStaffId] = useState("nora");
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const [step, setStep] = useState("");
  const [share, setShare] = useState(false);
  const [nextTeam, setNextTeam] = useState("");
  const [taught, setTaught] = useState("");
  const [saving, setSaving] = useState(false);
  const [scriptOpen, setScriptOpen] = useState(false);

  async function load() {
    const response = await fetch("/api/desk");
    const json = (await response.json()) as DeskSnapshot & { error?: string };
    if (!response.ok) throw new Error(json.error || "The desk could not load.");
    setData(json);
    setError("");
    return json;
  }

  useEffect(() => {
    const stored = window.localStorage.getItem("arbio-staff");
    if (stored) queueMicrotask(() => setStaffId(stored));
    const timer = window.setInterval(() => {
      void load().catch(() => undefined);
    }, 3000);
    queueMicrotask(() => {
      void load().catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "The desk could not load.");
      });
    });
    return () => window.clearInterval(timer);
  }, []);

  const tickets = useMemo(() => {
    const list = (data?.tickets ?? []).filter((ticket) =>
      matches(ticket, { status: statusFilter, urgency: urgencyFilter, due: dueFilter, needsOnly }),
    );
    return list.sort((a, b) => {
      const rank = (URGENCY_RANK[a.urgency] ?? 2) - (URGENCY_RANK[b.urgency] ?? 2);
      const urgency = urgencyOrder === "least" ? -rank : rank;
      if (urgency !== 0) return urgency;
      const attention = Number(needsSomeone(b)) - Number(needsSomeone(a));
      if (attention !== 0) return attention;
      return b.updatedAt.localeCompare(a.updatedAt);
    });
  }, [data, statusFilter, urgencyFilter, urgencyOrder, dueFilter, needsOnly]);

  const opened = data?.tickets.find((ticket) => ticket.id === selectedId) ?? null;
  const selected = opened ?? (screen === "case" ? tickets[0] ?? null : null);
  const draft = selected ? (selected.id in drafts ? drafts[selected.id] : selected.suggestedReply) : "";
  const replyRef = useRef<HTMLTextAreaElement>(null);
  const threadRef = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const node = replyRef.current;
    if (!node) return;
    node.style.height = "auto";
    const full = node.scrollHeight;
    if (full < 24) return;
    node.style.height = `${Math.min(full, 168)}px`;
  }, [draft, selected?.id]);

  function setDraft(text: string) {
    if (!selected) return;
    setDrafts((current) => ({ ...current, [selected.id]: text }));
  }

  const staff = data?.staff.find((person) => person.id === staffId) ?? data?.staff[0];

  async function act(id: string, body: Record<string, unknown>) {
    setSaving(true);
    setError("");
    try {
      const response = await fetch(`/api/tickets/${id}`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ...body, staffId }),
      });
      const json = (await response.json()) as DeskSnapshot & { error?: string };
      if (!response.ok) throw new Error(json.error || "That did not save.");
      setData(json);
      return json;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "That did not save.");
      return null;
    } finally {
      setSaving(false);
    }
  }

  function choose(id: string) {
    setSelectedId(id);
    setTaught("");
    setNote("");
    setStep("");
    setShare(false);
    setScreen("case");
    const ticket = data?.tickets.find((item) => item.id === id);
    setNextTeam(ticket?.team ?? "");
  }

  async function resetSample() {
    try {
      const response = await fetch("/api/reset", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ confirm: "reset-sample" }),
      });
      const json = (await response.json()) as DeskSnapshot & { error?: string };
      if (!response.ok) throw new Error(json.error || "Reset failed");
      setData(json);
      setSelectedId(null);
      setScreen("dashboard");
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Reset failed");
    }
  }

  const threadIds = new Set(
    [selected?.conversationId, ...(selected?.linked.map((link) => link.conversationId) ?? [])].filter(Boolean),
  );
  const thread = (data?.messages ?? []).filter((message) => threadIds.has(message.conversationId));

  useLayoutEffect(() => {
    const node = threadRef.current;
    if (!node) return;
    node.scrollTop = node.scrollHeight;
  }, [thread.length, selected?.id]);
  const log = (data?.events ?? []).filter((event) => event.ticketId === selected?.id).slice(0, 2);
  const needsOwner = (data?.tickets ?? []).filter(needsSomeone).length;
  const guest = selected ? firstName(selected.stay.guest) : "the guest";
  const situation = selected ? statusOf(selected) : null;

  return (
    <div className="desk flex h-dvh flex-col overflow-hidden bg-[#f7f6f3] text-base text-[#2c2a26]">
      <header className="flex items-center gap-3 border-b border-ink/10 px-4 py-3">
        <Link href="/" aria-label="Arbio" className="text-ink">
          <Logo className="h-6 w-auto" />
        </Link>
        <p className="text-lg leading-none">Desk</p>
        <div className="ml-auto flex items-center gap-2">
          <label className="flex items-center gap-2 text-sm">
            <span className="sr-only">You are</span>
            <select
              className="max-w-[9.5rem] truncate bg-transparent text-sm outline-none sm:max-w-none"
              value={staffId}
              onChange={(event) => {
                setStaffId(event.target.value);
                window.localStorage.setItem("arbio-staff", event.target.value);
              }}
            >
              {data?.staff.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={() => setScriptOpen((open) => !open)}
            className={`rounded-lg px-3 py-2 text-sm ${scriptOpen ? "bg-lime" : "bg-mist"}`}
          >
            Demo
          </button>
          <Link href="/" className="hidden rounded-lg px-2 py-2 text-sm sm:inline">
            Site
          </Link>
        </div>
      </header>

      {scriptOpen ? (
        <div className="shrink-0 border-b border-ink/10 bg-lime/50 px-4 py-4">
          <div className="flex items-start justify-between gap-4">
            <div>
              <p className="text-lg leading-snug">A path through the desk</p>
              <ol className="mt-2 space-y-1 text-base leading-6">
                {demo.map((item, index) => (
                  <li key={item} className="flex gap-3">
                    <span className="w-5 shrink-0 text-quiet tabular-nums">{index + 1}</span>
                    <span>{item}</span>
                  </li>
                ))}
              </ol>
            </div>
            <button type="button" onClick={() => void resetSample()} className="shrink-0 rounded-lg bg-white px-3 py-2 text-sm">
              Reset sample
            </button>
          </div>
        </div>
      ) : null}

      <div className="flex gap-6 border-b border-ink/10 px-4">
        <button
          type="button"
          onClick={() => {
            setMode("cases");
            setScreen("dashboard");
          }}
          className={`border-b-2 py-3 text-base ${mode === "cases" && screen === "dashboard" ? "border-ink" : "border-transparent text-quiet"}`}
        >
          Dashboard
        </button>
        {opened ? (
          <button
            type="button"
            onClick={() => {
              setMode("cases");
              setScreen("case");
            }}
            className={`border-b-2 py-3 text-base ${mode === "cases" && screen === "case" ? "border-ink" : "border-transparent text-quiet"}`}
          >
            {firstName(opened.stay.guest)}
          </button>
        ) : null}
        <button
          type="button"
          onClick={() => setMode("playbook")}
          className={`border-b-2 py-3 text-base ${mode === "playbook" ? "border-ink" : "border-transparent text-quiet"}`}
        >
          Guides
        </button>
      </div>

      {mode === "cases" && screen === "case" ? (
        <div className="border-b border-ink/10 px-4 py-3">
          <button
            type="button"
            onClick={() => setScreen("dashboard")}
            className="text-base"
          >
            ← Back
          </button>
        </div>
      ) : mode === "cases" ? (
        <div className="flex flex-wrap items-center gap-2 border-b border-ink/10 px-4 py-3">
          <FilterMenu
            label="Status"
            value={statusFilter}
            options={[
              { id: "active", label: "Not done" },
              { id: "pending", label: "Pending" },
              { id: "progress", label: "In progress" },
              { id: "done", label: "Done" },
              { id: "all", label: "All" },
            ]}
            onChange={setStatusFilter}
          />
          <FilterMenu
            label="Urgency"
            value={urgencyFilter}
            options={[
              { id: "any", label: "Any" },
              ...["urgent", "high", "normal", "low"].map((id) => ({ id, label: URGENCY_LABEL[id] })),
            ]}
            onChange={setUrgencyFilter}
            order={{
              label: "Order",
              value: urgencyOrder,
              options: [
                { id: "grouped", label: "By due date" },
                { id: "most", label: "Most urgent first" },
                { id: "least", label: "Least urgent first" },
              ],
              onChange: setUrgencyOrder,
            }}
          />
          <FilterMenu
            label="Due"
            value={dueFilter}
            options={[
              { id: "any", label: "Any" },
              ...DUE_ORDER.filter((id) => id !== "done").map((id) => ({ id, label: DUE_LABEL[id] })),
            ]}
            onChange={setDueFilter}
          />
          <button
            type="button"
            onClick={() => setNeedsOnly((current) => !current)}
            className={`rounded-md px-2 py-1 text-sm ${needsOnly ? "bg-ink text-white" : needsOwner > 0 ? "bg-lime text-ink" : "text-ink hover:bg-ink/[0.06]"}`}
          >
            Needs someone{needsOwner > 0 ? ` · ${needsOwner}` : ""}
          </button>
        </div>
      ) : null}

      {error ? <p className="bg-lime px-4 py-3 text-base leading-6">{error}</p> : null}

      {!data ? (
        <p className="px-4 py-10 text-lg text-quiet">Opening the desk…</p>
      ) : mode === "cases" && screen === "dashboard" ? (
        <CaseDashboard
          tickets={tickets}
          saving={saving}
          onOpen={choose}
          onDue={(id, due) => void act(id, { action: "due", due })}
          onStatus={(id, status) => void act(id, { action: "status", status })}
          order={urgencyOrder}
        />
      ) : mode === "playbook" ? (
        <PlaybookBoard data={data} />
      ) : (
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto md:grid md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)] md:grid-rows-1 md:overflow-hidden">
          {selected && situation ? (
            <>
              <section className="order-2 flex min-h-[28rem] shrink-0 flex-col border-t border-ink/10 bg-[#f3f1ec] md:h-full md:min-h-0 md:overflow-hidden md:border-t-0 md:border-l">
                <div className="shrink-0 border-b border-ink/10 bg-[#f7f6f3] px-4 py-3">
                  <p className="text-sm text-[#6f6b64]">Chat</p>
                </div>
                <div ref={threadRef} className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4">
                  {selected.linked.length > 1 ? (
                    <p className="rounded-2xl bg-white px-3 py-3 text-base leading-6">
                      One case for {selected.linked.map((link) => `${link.guest} in ${link.unit}`).join(" and ")}.
                    </p>
                  ) : null}
                  {thread.map((message) => {
                    const mine = message.role !== "guest";
                    return (
                      <div key={message.id} className={`flex ${mine ? "justify-end" : "justify-start"}`}>
                        <div className="max-w-full">
                          <p className={`text-sm text-[#6f6b64] ${mine ? "text-right" : ""}`}>
                            {message.author} · {berlinStamp(message.createdAt)}
                          </p>
                          <p className={`mt-1 rounded-2xl px-3.5 py-3 text-base leading-7 ${mine ? "bg-[#d9d2c5]" : "bg-white"}`}>
                            {message.body}
                          </p>
                        </div>
                      </div>
                    );
                  })}
                  {log.map((event) => (
                    <p key={event.id} className="text-center text-sm leading-6 text-quiet">
                      {event.body}
                    </p>
                  ))}
                </div>
                <form
                  className="shrink-0 border-t border-ink/10 bg-[#f7f6f3] px-4 py-3"
                  onSubmit={(event) => {
                    event.preventDefault();
                    if (!draft.trim()) return;
                    void act(selected.id, { action: "reply", body: draft }).then((next) => {
                      if (next) setDraft("");
                    });
                  }}
                >
                  <label htmlFor="reply" className="text-sm text-quiet">
                    Message to {guest}
                  </label>
                  <div className="mt-2 flex items-end gap-2">
                    <textarea
                      id="reply"
                      ref={replyRef}
                      value={draft}
                      onChange={(event) => setDraft(event.target.value)}
                      rows={2}
                      placeholder="Write what they should hear."
                      className="max-h-[168px] w-full resize-none overflow-y-auto rounded-xl bg-[#fbfaf8] px-3 py-2.5 text-base leading-7 outline-none ring-1 ring-ink/10 placeholder:text-[#6f6b64]"
                    />
                    <button type="submit" disabled={saving || !draft.trim()} className="h-11 shrink-0 rounded-xl bg-ink px-4 text-base text-white disabled:opacity-40">
                      Send
                    </button>
                  </div>
                  <p className="mt-2 hidden text-sm leading-5 text-quiet sm:block">They see this as {staff?.name ?? "you"}. Not the case notes.</p>
                </form>
              </section>

              <aside className="order-1 flex shrink-0 flex-col bg-[#fbfaf8] md:h-full md:min-h-0 md:overflow-hidden">
                <div className="shrink-0 border-b border-ink/10 px-4 py-4 sm:px-5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`rounded-full px-2.5 py-1 text-sm ${whenClass(dueWindow(selected.slaDue, selected.status))}`}>
                      {DUE_LABEL[dueWindow(selected.slaDue, selected.status)]}
                    </span>
                    <span className={`rounded-full px-2.5 py-1 text-sm ${urgencyClass(selected.urgency)}`}>
                      {URGENCY_LABEL[selected.urgency] ?? "Normal"}
                    </span>
                    <StatusField
                      status={selected.status}
                      disabled={saving}
                      onChange={(next) => void act(selected.id, { action: "status", status: next })}
                    />
                    <span className="text-sm text-quiet">{selected.code}</span>
                    {selected.status === "resolved" && !selected.slaDue ? null : (
                      <span className="sm:ml-auto">
                        <DueField
                          value={selected.slaDue}
                          disabled={saving}
                          onCommit={(due) => void act(selected.id, { action: "due", due })}
                        />
                      </span>
                    )}
                  </div>
                  <h1 className="mt-3 text-xl leading-snug sm:text-2xl">{selected.stay.guest}</h1>
                  <p className="mt-1 text-base leading-snug sm:text-lg">{selected.title}</p>
                  <p className="mt-1 text-sm leading-5 text-quiet">
                    {selected.stay.unitName}, {selected.stay.city}
                  </p>
                </div>
                <div className="md:min-h-0 md:flex-1 md:overflow-y-auto">
                <div className="space-y-8 px-4 py-5 sm:px-5">
                  {selected.brief ? (
                    <div>
                      <h2 className="text-sm text-[#6f6b64]">Debrief</h2>
                      <div className="mt-3 max-w-[36rem] space-y-3">
                        {readableLines(selected.brief.debrief).map((line, index) => (
                          <p key={`${index}-${line}`} className="text-base leading-7">{line}</p>
                        ))}
                      </div>
                      <p className="mt-4 max-w-[36rem] text-base leading-7">{situation.hint}</p>
                      <h2 className="mt-8 text-sm text-quiet">What we know</h2>
                      <dl className="mt-1">
                        {selected.brief.points.map((point) => (
                          <div key={point.label} className="grid gap-1 border-b border-ink/10 py-3 sm:grid-cols-[7.5rem_minmax(0,1fr)] sm:gap-4">
                            <dt className="text-sm text-[#6f6b64]">{point.label}</dt>
                            <dd className="max-w-[36rem] text-base leading-7">{point.value}</dd>
                          </div>
                        ))}
                      </dl>
                      <h2 className="mt-8 text-sm text-quiet">{selected.brief.gaps.length ? "Still missing" : "Nothing missing"}</h2>
                      {selected.brief.gaps.length ? (
                        <ul className="mt-3 space-y-2">
                          {selected.brief.gaps.map((gap) => (
                            <li key={gap} className="rounded-2xl bg-lime px-3 py-3 text-base leading-6">{gap}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="mt-3 text-base leading-6">You have what you need to go.</p>
                      )}
                    </div>
                  ) : (
                    <div>
                      <h2 className="text-sm text-[#6f6b64]">Debrief</h2>
                      <div className="mt-3 max-w-[36rem] space-y-3">
                        {readableLines(selected.summary).map((line, index) => (
                          <p key={`${index}-${line}`} className="text-base leading-7">{line}</p>
                        ))}
                      </div>
                      <p className="mt-4 max-w-[36rem] text-base leading-7">{situation.hint}</p>
                    </div>
                  )}
                  {needsSomeone(selected) ? (
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => void act(selected.id, { action: "claim" })}
                      className="h-12 w-full rounded-xl bg-ink text-base text-white"
                    >
                      I’ll take this
                    </button>
                  ) : null}
                  {selected.steps.length ? (
                    <section>
                      <h2 className="text-sm text-quiet">Steps</h2>
                      <ol className="mt-3 space-y-3">
                        {selected.steps.map((item, index) => (
                          <li key={item.id}>
                            <button
                              type="button"
                              onClick={() => void act(selected.id, { action: "step", stepId: item.id })}
                              className="flex w-full gap-3 text-left text-base leading-7"
                            >
                              <span className={`mt-0.5 grid size-7 shrink-0 place-items-center rounded-full border text-sm ${item.done ? "border-ink bg-ink text-white" : "border-ink/25"}`}>
                                {item.done ? "✓" : index + 1}
                              </span>
                              <span className={item.done ? "text-quiet line-through" : ""}>
                                {item.text}
                                {item.learned ? <span className="ml-2 text-sm text-ink no-underline">From the team</span> : null}
                              </span>
                            </button>
                          </li>
                        ))}
                      </ol>
                    </section>
                  ) : null}
                  {selected.brief ? null : (
                  <section>
                    <h2 className="text-sm text-quiet">From the stay</h2>
                    <dl className="mt-1">
                      {selected.facts.map((fact) => (
                        <div key={`${fact.label}-${fact.value}`} className="grid gap-1 border-b border-ink/10 py-3 sm:grid-cols-[7.5rem_minmax(0,1fr)] sm:gap-3">
                          <dt className="text-sm text-quiet">{fact.label}</dt>
                          <dd className="text-base leading-6">{fact.value}</dd>
                        </div>
                      ))}
                    </dl>
                    {selected.slaDue && selected.status !== "resolved" ? (
                      <p className="mt-3 text-sm text-quiet">Be there by {berlinStamp(selected.slaDue)}.</p>
                    ) : null}
                  </section>
                  )}
                  {selected.status === "in_progress" ? (
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => void act(selected.id, { action: "status", status: "resolved", notify: true })}
                      className="h-12 w-full rounded-xl bg-lime text-base"
                    >
                      Done, and tell {guest}
                    </button>
                  ) : null}
                  <div>
                    <p className="text-sm text-quiet">Did this way of handling it work?</p>
                    <div className="mt-2 grid grid-cols-2 gap-2">
                      <button type="button" disabled={saving} onClick={() => void act(selected.id, { action: "outcome", result: "worked" })} className="h-11 rounded-xl bg-mist text-base">
                        Yes
                      </button>
                      <button type="button" disabled={saving} onClick={() => void act(selected.id, { action: "outcome", result: "failed" })} className="h-11 rounded-xl bg-mist text-base">
                        No
                      </button>
                    </div>
                    {selected.status !== "resolved" && selected.status !== "in_progress" ? (
                      <button
                        type="button"
                        disabled={saving}
                        onClick={() => void act(selected.id, { action: "status", status: "resolved", notify: true })}
                        className="mt-3 h-11 w-full rounded-xl bg-white text-base ring-1 ring-ink/10"
                      >
                        Mark done and tell {guest}
                      </button>
                    ) : null}
                  </div>
                  <details className="rounded-2xl bg-mist p-4">
                    <summary className="cursor-pointer text-base">Move it to another team</summary>
                    <div className="mt-4 grid gap-3">
                      <label className="text-sm text-quiet">
                        Team
                        <select
                          className="mt-1 w-full rounded-xl bg-white px-3 py-2.5 text-base text-ink"
                          value={selected.team}
                          onChange={(event) => void act(selected.id, { action: "team", team: event.target.value })}
                        >
                          {Object.entries(TEAM_LABEL).map(([id, label]) => (
                            <option key={id} value={id}>{label}</option>
                          ))}
                        </select>
                      </label>
                      <label className="text-sm text-quiet">
                        How urgent
                        <select
                          className="mt-1 w-full rounded-xl bg-white px-3 py-2.5 text-base text-ink"
                          value={selected.urgency}
                          onChange={(event) => void act(selected.id, { action: "urgency", urgency: event.target.value })}
                        >
                          {["urgent", "high", "normal", "low"].map((item) => (
                            <option key={item} value={item}>{cap(item)}</option>
                          ))}
                        </select>
                      </label>
                      <label className="text-sm text-quiet">
                        When it needs doing
                        <select
                          className="mt-1 w-full rounded-xl bg-white px-3 py-2.5 text-base text-ink"
                          value={dueWindow(selected.slaDue, selected.status) === "done" ? "later" : dueWindow(selected.slaDue, selected.status)}
                          onChange={(event) => void act(selected.id, { action: "when", when: event.target.value })}
                        >
                          {DUE_ORDER.filter((item) => item !== "done").map((item) => (
                            <option key={item} value={item}>{DUE_LABEL[item]}</option>
                          ))}
                        </select>
                      </label>
                    </div>
                  </details>
                  <details className="rounded-2xl bg-lime/60 p-4">
                    <summary className="cursor-pointer text-base">Save a lesson for next time</summary>
                    <form
                      className="mt-4"
                      onSubmit={(event) => {
                        event.preventDefault();
                        void act(selected.id, {
                          action: "teach",
                          note,
                          step,
                          shareWithGuests: share,
                          team: nextTeam && nextTeam !== selected.team ? nextTeam : undefined,
                        }).then((next) => {
                          if (!next) return;
                          setNote("");
                          setStep("");
                          setTaught(share ? "The next guest with this problem will hear it." : "The desk will see this on the next case.");
                        });
                      }}
                    >
                      <p className="text-base leading-6">What should the next {selected.playbookTitle.toLowerCase()} case already know?</p>
                      <textarea
                        value={note}
                        onChange={(event) => setNote(event.target.value)}
                        rows={3}
                        placeholder="Write it the way the guest should hear it."
                        className="mt-3 w-full resize-none rounded-xl bg-white/80 p-3 text-base leading-6 outline-none placeholder:text-ink/40"
                      />
                      <input
                        value={step}
                        onChange={(event) => setStep(event.target.value)}
                        placeholder="A step for the person, if you want one"
                        className="mt-2 w-full rounded-xl bg-white/80 px-3 py-2.5 text-base outline-none placeholder:text-ink/40"
                      />
                      <label className="mt-3 flex items-start gap-2 text-base leading-6">
                        <input type="checkbox" checked={share} onChange={(event) => setShare(event.target.checked)} className="mt-1.5 size-4" />
                        The next guest hears this. It applies to every apartment with this problem.
                      </label>
                      <label className="mt-3 block text-sm text-quiet">
                        Next time, send it to
                        <select value={nextTeam} onChange={(event) => setNextTeam(event.target.value)} className="mt-1 w-full rounded-xl bg-white/80 px-3 py-2.5 text-base text-ink">
                          {Object.entries(TEAM_LABEL).map(([id, label]) => (
                            <option key={id} value={id}>{label}</option>
                          ))}
                        </select>
                      </label>
                      <button type="submit" disabled={saving || !note.trim()} className="mt-3 h-11 w-full rounded-xl bg-ink text-base text-white disabled:bg-white disabled:text-quiet">
                        Save lesson
                      </button>
                      {taught ? <p className="mt-2 text-base leading-6">{taught}</p> : null}
                    </form>
                  </details>
                </div>
                </div>
              </aside>
            </>
          ) : (
            <section className="hidden items-center px-6 text-lg text-quiet md:col-span-2 md:flex">Pick a case, or wait for a guest to write.</section>
          )}
        </div>
      )}
    </div>
  );
}

function DueField({ value, disabled, onCommit }: { value: string | null; disabled?: boolean; onCommit: (iso: string) => void }) {
  const buttonRef = useRef<HTMLButtonElement>(null);
  const popRef = useRef<HTMLDivElement>(null);
  const timeRef = useRef<HTMLInputElement>(null);
  const saveTimeRef = useRef<() => void>(() => {});
  const [open, setOpen] = useState(false);
  const [place, setPlace] = useState({ top: 0, left: 0 });
  const parsed = parseWall(berlinInputValue(value));
  const [cursor, setCursor] = useState<{ year: number; month: number }>(() => {
    const start = parsed ?? berlinToday();
    return { year: start.year, month: start.month };
  });

  function readTime() {
    const match = /^(\d{1,2}):(\d{2})$/.exec(timeRef.current?.value.trim() ?? "");
    if (!match || !parsed) return;
    const hour = Number(match[1]);
    const minute = Number(match[2]);
    if (hour > 23 || minute > 59) return;
    if (hour === parsed.hour && minute === parsed.minute) return;
    commitOn(parsed.year, parsed.month, parsed.day, hour, minute);
  }

  saveTimeRef.current = readTime;

  useEffect(() => {
    if (!open) return;
    function onPointer(event: MouseEvent) {
      const target = event.target as Node;
      if (buttonRef.current?.contains(target) || popRef.current?.contains(target)) return;
      saveTimeRef.current();
      setOpen(false);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        saveTimeRef.current();
        setOpen(false);
      }
    }
    function close() {
      saveTimeRef.current();
      setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    window.addEventListener("scroll", close, true);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", close, true);
    };
  }, [open]);

  function toggle() {
    if (disabled) return;
    const rect = buttonRef.current?.getBoundingClientRect();
    if (rect) {
      const width = 272;
      const height = 332;
      const left = Math.max(8, Math.min(rect.right - width, window.innerWidth - width - 8));
      const below = rect.bottom + 6;
      const top = below + height > window.innerHeight && rect.top > height + 8 ? rect.top - height - 6 : below;
      setPlace({ top, left });
    }
    if (parsed) setCursor({ year: parsed.year, month: parsed.month });
    setOpen((current) => !current);
  }

  function commitOn(year: number, month: number, day: number, hour: number, minute: number) {
    const due = fromBerlinInput(`${pad(year)}-${pad(month)}-${pad(day)}T${pad(hour)}:${pad(minute)}`);
    if (due) onCommit(due);
  }

  function commit(day: number, hour: number, minute: number) {
    commitOn(cursor.year, cursor.month, day, hour, minute);
  }

  const cells = monthCells(cursor.year, cursor.month);
  const monthName = new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric", timeZone: "UTC" }).format(
    new Date(Date.UTC(cursor.year, cursor.month - 1, 1)),
  );

  return (
    <div className="relative">
      <button
        ref={buttonRef}
        type="button"
        aria-label="Due date"
        aria-expanded={open}
        disabled={disabled}
        onClick={toggle}
        className="rounded-md px-1.5 py-1 text-left text-sm leading-5 text-ink hover:bg-ink/[0.06] disabled:opacity-50"
      >
        {parsed ? (
          <span>
            {notionDate(value)}
            <span className="text-quiet"> {notionTime(value)}</span>
          </span>
        ) : (
          <span className="text-muted">Empty</span>
        )}
      </button>
      {open ? (
        <div
          ref={popRef}
          className="fixed z-30 w-[272px] rounded-xl border border-ink/10 bg-white p-3 shadow-[0_8px_28px_rgba(18,18,18,0.12)]"
          style={{ top: place.top, left: place.left }}
        >
          <div className="flex items-center justify-between">
            <button type="button" aria-label="Previous month" onClick={() => setCursor((current) => shiftMonth(current, -1))} className="grid size-7 place-items-center rounded-md text-base hover:bg-mist">
              ‹
            </button>
            <p className="text-sm">{monthName}</p>
            <button type="button" aria-label="Next month" onClick={() => setCursor((current) => shiftMonth(current, 1))} className="grid size-7 place-items-center rounded-md text-base hover:bg-mist">
              ›
            </button>
          </div>
          <div className="mt-2 grid grid-cols-7 text-center text-xs text-muted">
            {["S", "M", "T", "W", "T", "F", "S"].map((day, index) => (
              <span key={`${day}-${index}`} className="py-1">{day}</span>
            ))}
          </div>
          <div className="grid grid-cols-7">
            {cells.map((day, index) => {
              if (!day) return <span key={`empty-${index}`} />;
              const selected = parsed?.year === cursor.year && parsed.month === cursor.month && parsed.day === day;
              const today = isBerlinToday(cursor.year, cursor.month, day);
              return (
                <button
                  key={day}
                  type="button"
                  onClick={() => commit(day, parsed?.hour ?? 18, parsed?.minute ?? 0)}
                  className={`mx-auto grid size-8 place-items-center rounded-full text-sm ${selected ? "bg-ink text-white" : "hover:bg-mist"} ${today && !selected ? "ring-1 ring-ink/25" : ""}`}
                >
                  {day}
                </button>
              );
            })}
          </div>
          <div className="mt-2 flex items-center justify-between border-t border-ink/10 pt-2 text-sm text-quiet">
            Time
            <input
              ref={timeRef}
              aria-label="Due time"
              inputMode="numeric"
              defaultValue={parsed ? `${pad(parsed.hour)}:${pad(parsed.minute)}` : "18:00"}
              key={parsed ? `${parsed.hour}:${parsed.minute}` : "empty"}
              onKeyDown={(event) => {
                if (event.key !== "Enter") return;
                event.preventDefault();
                readTime();
                setOpen(false);
              }}
              onBlur={readTime}
              className="w-14 bg-transparent text-right text-sm text-ink outline-none"
            />
          </div>
        </div>
      ) : null}
    </div>
  );
}

function parseWall(value: string) {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value);
  if (!match) return null;
  return {
    year: Number(match[1]),
    month: Number(match[2]),
    day: Number(match[3]),
    hour: Number(match[4]),
    minute: Number(match[5]),
  };
}

function berlinToday() {
  const [year, month, day] = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Berlin",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  })
    .format(new Date())
    .split("-")
    .map(Number);
  return { year, month, day };
}

function isBerlinToday(year: number, month: number, day: number) {
  const today = berlinToday();
  return today.year === year && today.month === month && today.day === day;
}

function shiftMonth(current: { year: number; month: number }, delta: number) {
  const date = new Date(Date.UTC(current.year, current.month - 1 + delta, 1));
  return { year: date.getUTCFullYear(), month: date.getUTCMonth() + 1 };
}

function monthCells(year: number, month: number) {
  const first = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
  const count = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const cells: Array<number | null> = Array.from({ length: first }, () => null);
  for (let day = 1; day <= count; day += 1) cells.push(day);
  while (cells.length % 7 !== 0) cells.push(null);
  return cells;
}

function pad(value: number) {
  return String(value).padStart(2, "0");
}

function FilterMenu({
  label,
  value,
  options,
  onChange,
  order,
}: {
  label: string;
  value: string;
  options: { id: string; label: string }[];
  onChange: (id: string) => void;
  order?: {
    label: string;
    value: string;
    options: { id: string; label: string }[];
    onChange: (id: string) => void;
  };
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const current = options.find((item) => item.id === value) ?? options[0];
  const currentOrder = order?.options.find((item) => item.id === order.value) ?? order?.options[0];
  const filtering = value !== options[0]?.id;
  const ordering = Boolean(order && order.value !== order.options[0]?.id);
  const active = filtering || ordering;
  const buttonLabel = filtering ? current.label : ordering ? currentOrder?.label : label;

  useEffect(() => {
    if (!open) return;
    function onPointer(event: MouseEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={root} className="relative">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((current) => !current)}
        className={`rounded-md px-2 py-1 text-sm ${active ? "bg-ink text-white" : "text-ink hover:bg-ink/[0.06]"}`}
      >
        {buttonLabel}
      </button>
      {open ? (
        <div className="absolute left-0 z-30 mt-1 min-w-44 rounded-xl border border-ink/10 bg-white p-1 shadow-[0_8px_28px_rgba(18,18,18,0.12)]">
          {options.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                onChange(item.id);
                setOpen(false);
              }}
              className={`block w-full rounded-lg px-3 py-2 text-left text-sm ${item.id === value ? "bg-mist" : "hover:bg-mist"}`}
            >
              {item.label}
            </button>
          ))}
          {order ? (
            <div className="mt-1 border-t border-ink/10 pt-1">
              <p className="px-3 py-1 text-xs text-quiet">{order.label}</p>
              {order.options.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    order.onChange(item.id);
                    setOpen(false);
                  }}
                  className={`block w-full rounded-lg px-3 py-2 text-left text-sm ${item.id === order.value ? "bg-mist" : "hover:bg-mist"}`}
                >
                  {item.label}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function StatusField({ status, disabled, onChange }: { status: string; disabled?: boolean; onChange: (stored: string) => void }) {
  const [open, setOpen] = useState(false);
  const [place, setPlace] = useState({ top: 0, left: 0 });
  const buttonRef = useRef<HTMLButtonElement>(null);
  const popRef = useRef<HTMLDivElement>(null);
  const work = workStatus(status);
  const label = WORK_STATUS.find((item) => item.id === work)?.label ?? "Pending";

  useEffect(() => {
    if (!open) return;
    function onPointer(event: MouseEvent) {
      const target = event.target as Node;
      if (buttonRef.current?.contains(target) || popRef.current?.contains(target)) return;
      setOpen(false);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        aria-label="Status"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => {
          const rect = buttonRef.current?.getBoundingClientRect();
          if (rect) {
            const width = 160;
            const height = 148;
            const left = Math.max(8, Math.min(rect.left, window.innerWidth - width - 8));
            const below = rect.bottom + 6;
            const top = below + height > window.innerHeight && rect.top > height ? rect.top - height - 6 : below;
            setPlace({ top, left });
          }
          setOpen((current) => !current);
        }}
        className={`inline-flex rounded-full px-2.5 py-1 text-sm disabled:opacity-50 ${statusClass(work)}`}
      >
        {label}
      </button>
      {open ? (
        <div
          ref={popRef}
          className="fixed z-30 min-w-40 rounded-xl border border-ink/10 bg-white p-1 shadow-[0_8px_28px_rgba(18,18,18,0.12)]"
          style={{ top: place.top, left: place.left }}
        >
          {WORK_STATUS.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setOpen(false);
                if (item.id !== work) onChange(item.stored);
              }}
              className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-mist ${item.id === work ? "bg-mist" : ""}`}
            >
              <span className={`rounded-full px-2 py-0.5 ${statusClass(item.id)}`}>{item.label}</span>
            </button>
          ))}
        </div>
      ) : null}
    </>
  );
}

function CaseRow({
  ticket,
  saving,
  onOpen,
  onDue,
  onStatus,
}: {
  ticket: Ticket;
  saving: boolean;
  onOpen: (id: string) => void;
  onDue: (id: string, due: string) => void;
  onStatus: (id: string, status: string) => void;
}) {
  const window = dueWindow(ticket.slaDue, ticket.status);
  return (
    <li className="py-5 hover:bg-mist/70">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`inline-flex rounded-full px-2.5 py-1 text-sm ${whenClass(window)}`}>
          {DUE_LABEL[window]}
        </span>
        <span className={`inline-flex rounded-full px-2.5 py-1 text-sm ${urgencyClass(ticket.urgency)}`}>
          {URGENCY_LABEL[ticket.urgency] ?? "Normal"}
        </span>
        <StatusField status={ticket.status} disabled={saving} onChange={(next) => onStatus(ticket.id, next)} />
        <span className="text-sm text-quiet">{ticket.code}</span>
        <span className="flex w-full flex-wrap items-center justify-end gap-2 sm:ml-auto sm:w-auto">
          {ticket.status === "resolved" && !ticket.slaDue ? null : (
            <DueField value={ticket.slaDue} disabled={saving} onCommit={(due) => onDue(ticket.id, due)} />
          )}
        </span>
      </div>
      <button type="button" onClick={() => onOpen(ticket.id)} className="mt-3 block w-full text-left">
        <span className="block text-xl leading-snug">{ticket.title}</span>
        <span className="mt-1 block text-base leading-6 text-quiet">
          {ticket.stay.guest} · {ticket.stay.unitName}, {ticket.stay.city} · {TEAM_LABEL[ticket.team] ?? ticket.team}
        </span>
      </button>
    </li>
  );
}

function CaseDashboard({
  tickets,
  saving,
  onOpen,
  onDue,
  onStatus,
  order,
}: {
  tickets: Ticket[];
  saving: boolean;
  onOpen: (id: string) => void;
  onDue: (id: string, due: string) => void;
  onStatus: (id: string, status: string) => void;
  order: string;
}) {
  const urgent = tickets.filter((ticket) => ticket.urgency === "urgent" && ticket.status !== "resolved").length;
  const ordered = order === "most" || order === "least";
  const intro = ordered
    ? `${tickets.length === 1 ? "1 case" : `${tickets.length} cases`}, ${order === "least" ? "least urgent first" : "most urgent first"}`
    : `${tickets.length === 1 ? "1 case" : `${tickets.length} cases`}, grouped by when they need doing. The most urgent is first in each group`;
  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-6">
        <h1 className="text-3xl leading-none tracking-[-0.02em] sm:text-4xl">Cases</h1>
        <p className="mt-3 max-w-2xl text-base leading-6 text-quiet">
          {intro}
          {urgent > 0 ? `. ${urgent === 1 ? "1 is urgent" : `${urgent} are urgent`}` : ""}.
        </p>
        {tickets.length === 0 ? (
          <p className="mt-8 text-lg leading-7">Nothing in this list. Try another filter, or wait for a guest to write.</p>
        ) : ordered ? (
          <ul className="mt-8 divide-y divide-ink/10 border-y border-ink/10">
            {tickets.map((ticket) => (
              <CaseRow key={ticket.id} ticket={ticket} saving={saving} onOpen={onOpen} onDue={onDue} onStatus={onStatus} />
            ))}
          </ul>
        ) : (
          <div className="mt-8 space-y-10">
            {DUE_ORDER.map((window) => {
              const rows = tickets.filter((ticket) => dueWindow(ticket.slaDue, ticket.status) === window);
              if (rows.length === 0) return null;
              return (
                <section key={window}>
                  <h2 className="text-2xl leading-none">{DUE_LABEL[window]}</h2>
                  <ul className="mt-3 divide-y divide-ink/10 border-y border-ink/10">
                    {rows.map((ticket) => (
                      <CaseRow key={ticket.id} ticket={ticket} saving={saving} onOpen={onOpen} onDue={onDue} onStatus={onStatus} />
                    ))}
                  </ul>
                </section>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

function PlaybookBoard({ data }: { data: DeskSnapshot }) {
  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto grid max-w-5xl gap-4 px-4 py-6">
        <p className="max-w-2xl text-2xl leading-snug tracking-[-0.02em]">
          These are the situations the desk already knows. A case uses one. A lesson you save shows up here.
        </p>
        {data.playbooks.map((playbook) => (
          <article key={playbook.id} className="rounded-card border border-ink/10 p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-[1.75rem] leading-tight tracking-[-0.02em]">{playbook.title}</h2>
                <p className="mt-2 text-base leading-7 text-quiet">
                  {SOLVABLE_LABEL[playbook.solvable]} · {TEAM_LABEL[playbook.team]} · {SCOPE_LABEL[playbook.scope]}
                </p>
              </div>
              <p className="text-sm text-quiet">
                {Math.round(playbook.confidence * 100)}% sure · {playbook.timesSeen} {playbook.timesSeen === 1 ? "case" : "cases"} · {playbook.timesCorrected} {playbook.timesCorrected === 1 ? "correction" : "corrections"}
              </p>
            </div>
            <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-mist">
              <div className="h-full bg-lime" style={{ width: `${Math.round(playbook.confidence * 100)}%` }} />
            </div>
            <ol className="mt-4 space-y-2 text-base leading-6">
              {playbook.steps.map((item, index) => (
                <li key={item} className="flex gap-3">
                  <span className="w-5 shrink-0 text-right text-sm text-quiet tabular-nums">{index + 1}</span>
                  <span>{item}</span>
                </li>
              ))}
            </ol>
            {playbook.learned.length ? (
              <ul className="mt-4 space-y-2">
                {playbook.learned.map((item) => (
                  <li key={item.id} className={`rounded-xl px-3 py-2.5 text-base leading-6 ${item.internal ? "bg-mist" : "bg-lime/70"}`}>
                    <span className="text-sm text-quiet">
                      {item.internal ? "Desk only" : "Told to the guest"} · {item.source}
                    </span>
                    <p className="mt-1">{item.textEn}</p>
                  </li>
                ))}
              </ul>
            ) : null}
          </article>
        ))}
      </div>
    </div>
  );
}

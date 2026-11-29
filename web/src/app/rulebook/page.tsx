import Link from "next/link";
import { connection } from "next/server";
import { Suspense } from "react";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";
import { Button } from "@/components/ui/button";
import {
  FIXFLOW_API,
  getRulebook,
  getServices,
  type Order,
  type Rule,
  type ServiceDef,
  type TeamCard,
} from "@/lib/fixflow";

const STATUS: Record<string, { label: string; cell: string; bar: string }> = {
  settled: { label: "Settled", cell: "bg-lime/40 text-ink", bar: "bg-ink" },
  contested: { label: "Contested", cell: "bg-[#fdf3d7] text-ink", bar: "bg-[#c99a16]" },
  stale: { label: "Stale", cell: "bg-mist text-quiet", bar: "bg-muted" },
  gap: { label: "Gap", cell: "bg-[#fbe3e3] text-ink", bar: "bg-[#c0504a]" },
};

function Cap({ cap, card }: { cap: string; card: TeamCard }) {
  const may = card.may.includes(cap);
  const not = card.may_not.includes(cap);
  const tone = may
    ? "bg-lime/50 text-ink"
    : not
      ? "bg-[#fbe3e3] text-ink line-through decoration-ink/40"
      : "bg-mist text-muted";
  return (
    <span className={`rounded-md px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em] ${tone}`}>
      {cap.replace(/_/g, " ")}
    </span>
  );
}

function RuleCard({ rule }: { rule: Rule }) {
  const s = STATUS[rule.status] ?? STATUS.settled;
  return (
    <article className="rounded-card border border-ink/10 bg-white p-5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[11px] text-muted">{rule.id}</span>
        <span className={`rounded-md px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em] ${s.cell}`}>{s.label}</span>
        {rule.scope === "internal" ? (
          <span className="rounded-md bg-mist px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em] text-quiet">
            internal only
          </span>
        ) : null}
        {rule.debt > 0 ? (
          <span className="rounded-md bg-[#fdf3d7] px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em]">
            {rule.debt} case{rule.debt > 1 ? "s" : ""} waiting
          </span>
        ) : null}
      </div>
      <p className="mt-3 text-lg leading-snug">
        <span className="font-mono text-[11px] uppercase tracking-[0.08em] text-muted">If </span>
        {rule.if}
      </p>
      {rule.then ? (
        <p className="mt-1 text-lg leading-snug">
          <span className="font-mono text-[11px] uppercase tracking-[0.08em] text-muted">Then </span>
          {rule.then}
        </p>
      ) : null}
      {rule.note ? <p className="mt-3 text-base leading-6 text-quiet">Not settled: {rule.note}</p> : null}
      <blockquote className="mt-4 border-l-2 border-line pl-4 text-base leading-6 text-quiet">
        “{rule.source.quote}”
        <span className="mt-1 block font-mono text-[10px] uppercase tracking-[0.08em] text-muted">
          {rule.source.doc} · {rule.source.section}
        </span>
      </blockquote>
      {rule.amendments.map((a) => (
        <p key={a.at} className="mt-3 rounded-xl bg-lime/40 p-3 text-base leading-6">
          <span className="font-mono text-[10px] uppercase tracking-[0.08em]">Answered by {a.by}</span>
          <span className="mt-1 block">{a.answer}</span>
        </p>
      ))}
    </article>
  );
}

const STATE_TONE: Record<string, string> = {
  confirmed: "bg-lime/60 text-ink",
  awaiting_approval: "bg-[#fdf3d7] text-ink",
  declined: "bg-mist text-quiet",
  failed: "bg-[#fbe3e3] text-ink",
  requested: "bg-mist text-quiet",
};

function ServiceCard({ s }: { s: ServiceDef }) {
  return (
    <article className="rounded-card border border-ink/10 bg-white p-5">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-xl leading-tight">{s.label}</h3>
        <span className="font-mono text-[11px] uppercase tracking-[0.08em] text-quiet">
          ~&euro;{s.typical_eur}
        </span>
      </div>
      <p className="mt-2 text-base leading-6 text-quiet">{s.describe}</p>
      <p className="mt-4 font-mono text-[10px] uppercase tracking-[0.08em] text-muted">
        Needs {s.capability.replace(/_/g, " ")}
        {s.reversible ? "" : " · not reversible"}
      </p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {s.teams_that_may.length ? (
          s.teams_that_may.map((t) => (
            <span key={t} className="rounded-md bg-lime/50 px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em]">
              {t}
            </span>
          ))
        ) : (
          <span className="rounded-md bg-mist px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em] text-quiet">
            nobody may, on the current cards
          </span>
        )}
      </div>
    </article>
  );
}

function OrderRow({ o }: { o: Order }) {
  const ref = (o.detail?.reference as string) || null;
  return (
    <li className="flex flex-wrap items-center gap-3 border-b border-ink/10 py-3 last:border-0">
      <span className="font-mono text-[11px] text-muted">{o.id}</span>
      <span className="text-base">{o.label}</span>
      <span className={`rounded-md px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em] ${STATE_TONE[o.state]}`}>
        {o.state.replace(/_/g, " ")}
      </span>
      <span className="font-mono text-[11px] text-quiet">&euro;{o.cost_eur.toFixed(0)}</span>
      {o.approver && o.state === "awaiting_approval" ? (
        <span className="text-base text-quiet">waiting for {o.approver}</span>
      ) : null}
      {ref ? <span className="font-mono text-[11px] text-quiet">{ref}</span> : null}
      <span className="ml-auto font-mono text-[10px] uppercase tracking-[0.08em] text-muted">simulated</span>
    </li>
  );
}

async function Ledger() {
  await connection();
  const [book, services] = await Promise.all([getRulebook(), getServices()]);

  if (!book) {
    return (
      <>
        <main className="mx-auto max-w-6xl px-4 py-24 lg:px-6">
          <p className="pill-lime">Playbook ledger</p>
          <h1 className="mt-4 max-w-3xl text-4xl leading-none sm:text-6xl">The rulebook is not reachable.</h1>
          <p className="mt-6 max-w-2xl text-lg leading-7 text-quiet">
            This page reads the live FixFlow engine at <span className="font-mono text-base">{FIXFLOW_API}</span>. Set{" "}
            <span className="font-mono text-base">NEXT_PUBLIC_FIXFLOW_API</span> to its public URL and reload.
          </p>
        </main>
        <SiteFooter />
      </>
    );
  }

  const { counts, rules, sources, built_at } = book.ledger;
  const open = rules.filter((r) => ["contested", "gap"].includes(r.status) && r.scope !== "internal");
  const caps = Object.keys(book.capabilities);

  return (
    <>
      <main>
        <section className="mx-auto max-w-6xl px-4 pt-16 lg:px-6">
          <p className="inline-flex rounded-md bg-lime px-3 py-1 font-mono text-[11px] uppercase tracking-[0.08em]">
            Playbook ledger
          </p>
          <h1 className="mt-5 max-w-4xl text-4xl leading-none sm:text-6xl">
            The part that usually lives in people&apos;s heads.
          </h1>
          <p className="mt-6 max-w-2xl text-lg leading-7">
            Every rule here was taken from Arbio&apos;s own documents and keeps the sentence it came from. A rule whose
            quote is not found word for word is rejected, so nothing invented gets in. Where the documents disagree, the
            rule is held open and the desk is asked instead of guessing.
          </p>
        </section>

        <nav className="sticky top-16 z-30 mt-10 border-y border-ink/10 bg-white/90 backdrop-blur lg:top-20">
          <div className="mx-auto flex max-w-6xl gap-6 overflow-x-auto px-4 py-3 lg:px-6">
            {[
              ["#teams", "Who may do what"],
              ["#services", "What it can do"],
              ["#open", "What it will not guess"],
              ["#live", "Watch it work"],
            ].map(([href, label]) => (
              <a
                key={href}
                href={href}
                className="whitespace-nowrap font-mono text-[11px] uppercase tracking-[0.08em] text-quiet hover:text-ink"
              >
                {label}
              </a>
            ))}
          </div>
        </nav>

        <section className="mx-auto mt-12 grid max-w-6xl gap-3 px-4 sm:grid-cols-2 lg:grid-cols-4 lg:px-6">
          {[
            ["Rules", counts.total, "from their own documents"],
            ["Settled", counts.settled, "the desk can act alone"],
            ["Contested", counts.contested, "the documents disagree"],
            ["Gaps", counts.gap, "no written process"],
          ].map(([label, value, hint]) => (
            <div
              key={String(label)}
              className={`rounded-card p-6 ${
                label === "Contested" || label === "Gaps" ? "bg-ink text-white" : "bg-mist"
              }`}
            >
              <p
                className={`font-mono text-[11px] uppercase tracking-[0.08em] ${
                  label === "Contested" || label === "Gaps" ? "text-lime" : "text-quiet"
                }`}
              >
                {label}
              </p>
              <p className="mt-2 text-5xl leading-none">{String(value)}</p>
              <p
                className={`mt-2 text-base leading-6 ${
                  label === "Contested" || label === "Gaps" ? "text-white/70" : "text-quiet"
                }`}
              >
                {hint}
              </p>
            </div>
          ))}
        </section>

        <section id="teams" className="mx-auto mt-20 max-w-6xl scroll-mt-32 px-4 lg:px-6">
          <p className="inline-flex rounded-md bg-mist px-3 py-1 font-mono text-[11px] uppercase tracking-[0.08em]">
            The dial
          </p>
          <h2 className="mt-4 text-3xl leading-none sm:text-5xl">What each team may do on its own</h2>
          <p className="mt-4 max-w-2xl text-lg leading-7 text-quiet">
            Degrees of freedom, checked before the agent acts rather than suggested to it. Struck through is a thing the
            team may never do. Each card cites the Arbio sentence that grants or withholds it.
          </p>
          <div className="mt-8 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {Object.values(book.teams).map((card) => (
              <article key={card.team} className="rounded-card bg-mist p-6">
                <div className="flex items-baseline justify-between gap-3">
                  <h3 className="text-2xl leading-tight">{card.label}</h3>
                  {card.edited ? (
                    <span className="rounded-md bg-lime px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em]">
                      edited
                    </span>
                  ) : null}
                </div>
                <div className="mt-4 flex flex-wrap gap-1.5">
                  {caps.map((cap) => (
                    <Cap key={cap} cap={cap} card={card} />
                  ))}
                </div>
                <dl className="mt-5 flex gap-6 font-mono text-[11px] uppercase tracking-[0.08em] text-quiet">
                  <div>
                    <dt>Spend</dt>
                    <dd className="mt-1 text-lg text-ink">€{card.limits.spend_eur}</dd>
                  </div>
                  <div>
                    <dt>Compensation</dt>
                    <dd className="mt-1 text-lg text-ink">€{card.limits.compensation_eur}</dd>
                  </div>
                </dl>
                {card.note ? <p className="mt-4 text-base leading-6 text-quiet">{card.note}</p> : null}
                {Object.values(card.sources ?? {})
                  .slice(0, 1)
                  .map((s) => (
                    <blockquote key={s.rule} className="mt-4 border-l-2 border-line pl-4 text-base leading-6 text-quiet">
                      “{s.quote}”
                      <span className="mt-1 block font-mono text-[10px] uppercase tracking-[0.08em] text-muted">
                        {s.doc} · {s.rule}
                      </span>
                    </blockquote>
                  ))}
              </article>
            ))}
          </div>
          {book.limits_note ? (
            <p className="mt-6 max-w-3xl text-base leading-6 text-muted">{book.limits_note}</p>
          ) : null}
        </section>

        {services ? (
          <section id="services" className="mx-auto mt-24 max-w-6xl scroll-mt-32 px-4 lg:px-6">
            <p className="inline-flex rounded-md bg-mist px-3 py-1 font-mono text-[11px] uppercase tracking-[0.08em]">
              The hands
            </p>
            <h2 className="mt-4 text-3xl leading-none sm:text-5xl">What the desk can actually do</h2>
            <p className="mt-4 max-w-2xl text-lg leading-7 text-quiet">
              Routing a ticket tells a person what to do. These the agents can do themselves. The same card
              decides: inside its freedom an agent books it outright, over its limit the job waits for the
              team named on the card. Every booking here is simulated.
            </p>
            <div className="mt-8 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {services.catalogue.map((svc) => (
                <ServiceCard key={svc.key} s={svc} />
              ))}
            </div>
            {services.orders.length ? (
              <div className="mt-8 rounded-card bg-mist p-6">
                <div className="flex flex-wrap items-baseline gap-3">
                  <h3 className="text-2xl leading-tight">What has been arranged</h3>
                  {services.pending.length ? (
                    <span className="rounded-md bg-[#fdf3d7] px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em]">
                      {services.pending.length} waiting for a person
                    </span>
                  ) : (
                    <span className="rounded-md bg-lime px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em]">
                      nothing waiting
                    </span>
                  )}
                </div>
                <ul className="mt-3">
                  {services.orders.slice(-10).reverse().map((o) => (
                    <OrderRow key={o.id} o={o} />
                  ))}
                </ul>
              </div>
            ) : null}
          </section>
        ) : null}

        <section id="open" className="mx-auto mt-24 max-w-6xl scroll-mt-32 px-4 lg:px-6">
          <p className="inline-flex rounded-md bg-mist px-3 py-1 font-mono text-[11px] uppercase tracking-[0.08em]">
            The honesty
          </p>
          <h2 className="mt-4 text-3xl leading-none sm:text-5xl">Where the documents disagree</h2>
          <p className="mt-4 max-w-2xl text-lg leading-7 text-quiet">
            These {open.length} questions are not settled anywhere in writing. The desk takes the reversible action and
            asks the named person; the answer becomes a rule with their name on it.
          </p>
          <div className="mt-8 grid gap-4 lg:grid-cols-2">
            {open.slice(0, 8).map((rule) => (
              <RuleCard key={rule.id} rule={rule} />
            ))}
          </div>
        </section>

        <section id="live" className="mx-auto my-24 max-w-6xl scroll-mt-32 px-4 lg:px-6">
          <div className="rounded-card bg-ink p-8 text-white sm:p-12">
            <p className="inline-flex rounded-md bg-lime px-3 py-1 font-mono text-[11px] uppercase tracking-[0.08em] text-ink">
              Live
            </p>
            <h2 className="mt-5 max-w-3xl text-3xl leading-none sm:text-5xl">
              Watch the agents work the rulebook.
            </h2>
            <p className="mt-6 max-w-2xl text-lg leading-7 text-white/80">
              The operations view shows which agent is thinking, on what, and for how long, with the decision path lit
              for the case in front of you.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Button asChild variant="lime">
                <a href={`${FIXFLOW_API}/public/ops`}>Open live operations</a>
              </Button>
              <Button asChild variant="secondary">
                <Link href="/desk">Open the desk</Link>
              </Button>
            </div>
            <p className="mt-8 font-mono text-[11px] uppercase tracking-[0.08em] text-white/50">
              built {built_at} from {sources.join(" + ")}
            </p>
          </div>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}


function Loading() {
  return (
    <main className="mx-auto max-w-6xl px-4 py-24 lg:px-6">
      <p className="inline-flex rounded-md bg-lime px-3 py-1 font-mono text-[11px] uppercase tracking-[0.08em]">
        Playbook ledger
      </p>
      <h1 className="mt-5 max-w-4xl text-4xl leading-none sm:text-6xl">
        The part that usually lives in people&apos;s heads.
      </h1>
      <p className="mt-6 font-mono text-[11px] uppercase tracking-[0.08em] text-muted">Reading the rulebook…</p>
    </main>
  );
}

export default function RulebookPage() {
  return (
    <>
      <SiteHeader />
      <Suspense fallback={<Loading />}>
        <Ledger />
      </Suspense>
    </>
  );
}

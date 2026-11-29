// The FixFlow engine (multi-agent AI, Playbook Ledger, live ops) runs as a FastAPI service.
// Set NEXT_PUBLIC_FIXFLOW_API to its public URL; in development it defaults to the local one.
export const FIXFLOW_API =
  process.env.NEXT_PUBLIC_FIXFLOW_API?.replace(/\/$/, "") ?? "http://127.0.0.1:8077";

/** What the guest widget calls. Same-origin by default, proxied to the engine by a rewrite, so the
 *  browser never makes a cross-origin request and the widget behaves identically on any network. */
export const WIDGET_API =
  process.env.NEXT_PUBLIC_FIXFLOW_WIDGET_BASE?.replace(/\/$/, "") ?? "/fx";

export type Capability = string;

export type TeamCard = {
  team: string;
  label: string;
  icon: string;
  may: Capability[];
  may_not: Capability[];
  limits: { spend_eur: number; compensation_eur: number };
  note?: string;
  edited?: boolean;
  edited_by?: string;
  sources?: Record<string, { rule: string; quote: string; doc: string; section: string; status: string }>;
};

export type Rule = {
  id: string;
  if: string;
  then: string;
  because: string;
  status: "settled" | "contested" | "stale" | "gap";
  scope?: "guest" | "internal";
  note?: string | null;
  case_types?: string[];
  decider?: string | null;
  debt: number;
  amendments: { at: string; by: string; answer: string }[];
  source: { doc: string; section: string; quote: string; written?: string; author?: string };
};

export type Rulebook = {
  teams: Record<string, TeamCard>;
  capabilities: Record<string, string>;
  ledger: {
    built_at: string;
    sources: string[];
    counts: Record<string, number>;
    rules: Rule[];
  };
  limits_note?: string;
};

export type ServiceDef = {
  key: string;
  label: string;
  describe: string;
  capability: string;
  typical_eur: number;
  reversible: boolean;
  teams_that_may: string[];
  simulated: boolean;
};

export type Order = {
  id: string;
  service: string;
  label: string;
  team: string;
  cost_eur: number;
  state: "requested" | "awaiting_approval" | "confirmed" | "declined" | "failed";
  approver: string | null;
  simulated: boolean;
  detail: Record<string, unknown>;
  history: string[];
};

export type Services = { catalogue: ServiceDef[]; orders: Order[]; pending: Order[] };

export async function getServices(): Promise<Services | null> {
  for (const path of ["/public/api/services", "/api/services"]) {
    try {
      const r = await fetch(`${FIXFLOW_API}${path}`, { cache: "no-store", signal: AbortSignal.timeout(8000) });
      if (r.ok) return (await r.json()) as Services;
    } catch {
      // try the next path
    }
  }
  return null;
}

export async function getRulebook(): Promise<Rulebook | null> {
  // /public/rulebook is the read-only mirror: it is the only path exposed beyond the tailnet, so a
  // deployed site can show the live rulebook while the edit and amend endpoints stay private.
  for (const path of ["/public/rulebook", "/api/rulebook"]) {
    try {
      const r = await fetch(`${FIXFLOW_API}${path}`, {
        cache: "no-store",
        signal: AbortSignal.timeout(8000),
      });
      if (r.ok) return (await r.json()) as Rulebook;
    } catch {
      // try the next path
    }
  }
  return null; // the engine is not reachable from this deployment
}

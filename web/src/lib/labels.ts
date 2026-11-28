export const TEAM_LABEL: Record<string, string> = {
  "guest-care": "Guest care",
  cleaning: "Cleaning",
  maintenance: "Maintenance",
  local: "Local team",
  finance: "Finance",
};

export const STATUS_LABEL: Record<string, string> = {
  open: "Open",
  in_progress: "In progress",
  waiting_guest: "Waiting on guest",
  resolved: "Resolved",
};

export const SCOPE_LABEL: Record<string, string> = {
  reservation: "This stay",
  unit: "The apartment",
  building: "The building",
};

export const SOLVABLE_LABEL: Record<string, string> = {
  ai: "Arbio closes it",
  employee: "A person owns it",
  hybrid: "Arbio tries, then a person",
  routed: "Guest is told, a team still walks",
};

export const URGENCY_RANK: Record<string, number> = {
  urgent: 0,
  high: 1,
  normal: 2,
  low: 3,
};

export const URGENCY_LABEL: Record<string, string> = {
  urgent: "Urgent",
  high: "High",
  normal: "Normal",
  low: "Low",
};

export const DUE_LABEL: Record<string, string> = {
  now: "Now",
  today: "Today",
  tomorrow: "Tomorrow",
  later: "Later",
  done: "Done",
};

export const DUE_ORDER = ["now", "today", "tomorrow", "later", "done"] as const;

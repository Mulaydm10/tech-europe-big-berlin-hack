export type Lang = "en" | "de";

export type Team = "guest-care" | "cleaning" | "maintenance" | "local" | "finance";

export type Urgency = "low" | "normal" | "high" | "urgent";

export type TicketStatus = "open" | "in_progress" | "waiting_guest" | "resolved";

export type Scope = "reservation" | "unit" | "building";

export type Solvable = "ai" | "employee" | "hybrid" | "routed";

export type Phase = "greet" | "clarify" | "guide" | "resolve" | "route" | "escalate";

export type Learned = {
  id: string;
  kind: "tip" | "note" | "correction" | "outcome";
  internal: boolean;
  textEn: string;
  textDe: string;
  source: string;
  at: string;
};

export type Playbook = {
  id: string;
  title: string;
  solvable: Solvable;
  team: Team;
  urgency: Urgency;
  scope: Scope;
  patterns: string[];
  confidence: number;
  timesSeen: number;
  timesCorrected: number;
  steps: string[];
  learned: Learned[];
};

export type Staff = {
  id: string;
  name: string;
  team: Team;
  city: string;
  role: string;
};

export type Fact = { label: string; value: string };

export type EmployeeBrief = {
  debrief: string;
  points: Fact[];
  gaps: string[];
};

export type Step = {
  id: string;
  text: string;
  done: boolean;
  learned: boolean;
};

export type LinkedStay = {
  reservationId: string;
  guest: string;
  unit: string;
  conversationId: string | null;
};

export type StayBrief = {
  reservationId: string;
  guest: string;
  language: string;
  channel: string;
  checkIn: string;
  checkOut: string;
  guests: number;
  status: string;
  nightlyRate: number;
  total: number;
  cityTax: number;
  unitId: string;
  unitName: string;
  city: string;
  district: string;
  address: string;
  buildingId: string;
};

export type Ticket = {
  id: string;
  code: string;
  conversationId: string;
  playbookId: string;
  playbookTitle: string;
  title: string;
  summary: string;
  guestUpdate: string;
  suggestedReply: string;
  team: Team;
  status: TicketStatus;
  urgency: Urgency;
  handledBy: "ai" | "person";
  scope: Scope;
  confidence: number;
  slaDue: string | null;
  createdAt: string;
  updatedAt: string;
  owner: Staff | null;
  facts: Fact[];
  steps: Step[];
  linked: LinkedStay[];
  stay: StayBrief;
  brief: EmployeeBrief | null;
};

export type ChatMessage = {
  id: string;
  conversationId: string;
  role: "guest" | "arbio" | "host";
  author: string;
  body: string;
  createdAt: string;
  playbookId: string | null;
};

export type DeskEvent = {
  id: string;
  ticketId: string | null;
  kind: string;
  body: string;
  createdAt: string;
};

export type PlaybookView = {
  id: string;
  title: string;
  solvable: Solvable;
  team: Team;
  urgency: Urgency;
  scope: Scope;
  confidence: number;
  timesSeen: number;
  timesCorrected: number;
  steps: string[];
  learned: Learned[];
};

export type DeskSnapshot = {
  revision: number;
  staff: Staff[];
  tickets: Ticket[];
  messages: ChatMessage[];
  events: DeskEvent[];
  playbooks: PlaybookView[];
};

export type GuestCare = {
  tone: "quiet" | "moving" | "done";
  title: string;
  detail: string;
} | null;

export type GuestSnapshot = {
  stays: {
    id: string;
    guest: string;
    unitName: string;
    city: string;
    district: string;
    checkIn: string;
    checkOut: string;
    status: string;
    image: string;
  }[];
  active: null | {
    reservationId: string;
    guest: string;
    firstName: string;
    language: string;
    unitName: string;
    city: string;
    district: string;
    address: string;
    checkIn: string;
    checkOut: string;
    guests: number;
    bedrooms: number;
    sqm: number;
    status: string;
    quietHours: string;
    parking: string;
    image: string;
    trip: {
      wifiSsid: string;
      wifiPassword: string;
      accessAvailable: boolean;
      accessCode: string | null;
      accessNotes: string;
      quietHours: string;
      nightlyRate: number;
      stayTotal: number;
      cityTax: number;
      nights: number;
      channel: string;
    };
    messages: {
      id: string;
      role: "guest" | "arbio" | "host";
      author: string;
      body: string;
      createdAt: string;
    }[];
    care: GuestCare;
  };
};

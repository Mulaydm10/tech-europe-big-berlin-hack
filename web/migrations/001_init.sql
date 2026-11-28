create table units (
  id text primary key,
  building_id text not null,
  name text not null,
  city text not null,
  district text not null,
  address text not null,
  bedrooms integer not null,
  max_guests integer not null,
  sqm integer not null,
  wifi_ssid text not null,
  wifi_password text not null,
  access_type text not null,
  access_code text not null,
  access_notes text not null,
  access_notes_de text not null,
  heating_notes text not null,
  heating_notes_de text not null,
  quiet_hours text not null,
  boiler text not null,
  last_maintenance text not null,
  cleanliness integer not null,
  parking text not null,
  turnover_ready boolean not null,
  same_day_turnover boolean not null,
  hotspot boolean not null,
  image text not null
);

create table reservations (
  id text primary key,
  unit_id text not null references units (id),
  guest_name text not null,
  guest_language text not null,
  channel text not null,
  check_in text not null,
  check_out text not null,
  guests integer not null,
  nightly_rate integer not null,
  total_amount integer not null,
  city_tax integer not null,
  status text not null
);

create table staff (
  id text primary key,
  name text not null,
  team text not null,
  city text not null,
  role text not null
);

create table playbooks (
  id text primary key,
  title text not null,
  solvable text not null,
  team text not null,
  urgency text not null,
  scope text not null,
  confidence double precision not null,
  times_seen integer not null,
  times_corrected integer not null,
  steps jsonb not null,
  learned jsonb not null
);

create table conversations (
  id text primary key,
  reservation_id text not null references reservations (id),
  created_at timestamptz not null default now()
);

create table messages (
  id text primary key,
  conversation_id text not null references conversations (id),
  role text not null,
  author text not null,
  body text not null,
  playbook_id text,
  created_at timestamptz not null default now()
);

create table tickets (
  id text primary key,
  code text not null unique,
  conversation_id text not null references conversations (id),
  playbook_id text not null references playbooks (id),
  unit_id text not null references units (id),
  building_id text not null,
  title text not null,
  summary text not null,
  guest_update text not null,
  suggested_reply text not null,
  team text not null,
  status text not null,
  urgency text not null,
  handled_by text not null,
  scope text not null,
  confidence double precision not null,
  owner_id text references staff (id),
  sla_due timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table ticket_links (
  ticket_id text not null references tickets (id),
  reservation_id text not null references reservations (id),
  primary key (ticket_id, reservation_id)
);

create table ticket_facts (
  id text primary key,
  ticket_id text not null references tickets (id),
  position integer not null,
  label text not null,
  value text not null
);

create table ticket_steps (
  id text primary key,
  ticket_id text not null references tickets (id),
  position integer not null,
  text text not null,
  done boolean not null default false,
  learned boolean not null default false
);

create table events (
  id text primary key,
  ticket_id text references tickets (id),
  kind text not null,
  body text not null,
  created_at timestamptz not null default now()
);

create table learnings (
  id text primary key,
  playbook_id text not null references playbooks (id),
  ticket_id text references tickets (id),
  kind text not null,
  note text not null,
  created_at timestamptz not null default now()
);

create table meta (
  key text primary key,
  value text not null
);

create index tickets_status_idx on tickets (status, updated_at desc);
create index messages_conversation_idx on messages (conversation_id, created_at);

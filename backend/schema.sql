create table if not exists leads (
  id uuid primary key,
  content_hash text not null unique,
  status text not null,
  created_at timestamptz not null default now(),
  data jsonb not null
);
create index if not exists leads_status_idx on leads (status, created_at desc);

create table if not exists batches (
  id uuid primary key,
  created_at timestamptz not null default now(),
  data jsonb not null
);

create table if not exists settings (
  key text primary key,
  value text not null
);

-- Block public access. Only the backend (secret key) can read or write.
alter table leads enable row level security;
alter table batches enable row level security;
alter table settings enable row level security;

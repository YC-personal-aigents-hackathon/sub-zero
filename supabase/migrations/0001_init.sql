-- Subzero schema. Source of truth: specs/001-cancel-subscription-agent/data-model.md

create type subscription_status as enum ('active', 'cancel-pending', 'cancelled');
create type request_state as enum ('running', 'awaiting_approval', 'verifying', 'done');
create type request_outcome as enum ('pass', 'fail', 'stopped_safely');
create type policy_result as enum ('allow', 'block', 'needs_approval');
create type approval_status as enum ('pending', 'approved', 'declined');
create type offer_decision as enum ('declined', 'accepted_within_cap');
create type channel_kind as enum ('imessage', 'web');
create type action_source as enum ('loop', 'playbook');

create table subscriptions (
  id uuid primary key default gen_random_uuid(),
  user_ref text not null,
  service text not null,
  monthly_price numeric(10,2) not null check (monthly_price >= 0),
  cap numeric(10,2) not null check (cap >= 0),
  site_domain text not null,
  adapter text not null,
  status subscription_status not null default 'active',
  created_at timestamptz not null default now()
);

-- limit always equals subscriptions.cap (kept in sync by trigger below)
create table virtual_cards (
  id uuid primary key default gen_random_uuid(),
  subscription_id uuid not null unique references subscriptions(id) on delete cascade,
  "limit" numeric(10,2) not null check ("limit" >= 0),
  spent numeric(10,2) not null default 0 check (spent >= 0)
);

create function sync_card_limit() returns trigger language plpgsql set search_path = '' as $$
begin
  insert into public.virtual_cards (subscription_id, "limit") values (new.id, new.cap)
  on conflict (subscription_id) do update set "limit" = excluded."limit";
  return new;
end $$;
create trigger subscriptions_card_sync after insert or update of cap on subscriptions
  for each row execute function sync_card_limit();

create table cancel_requests (
  id uuid primary key default gen_random_uuid(),
  subscription_id uuid not null references subscriptions(id) on delete cascade,
  channel channel_kind not null,
  state request_state not null default 'running',
  outcome request_outcome,
  session_id text,
  trace_url text,
  recording_url text,
  started_at timestamptz not null default now(),
  ended_at timestamptz
);

create table action_log (
  id bigint generated always as identity primary key,
  request_id uuid not null references cancel_requests(id) on delete cascade,
  step_no int not null,
  action jsonb not null,
  source action_source not null,
  policy_result policy_result not null,
  rule_id text,
  reason text,
  created_at timestamptz not null default now()
);

create table approvals (
  id uuid primary key default gen_random_uuid(),
  request_id uuid not null references cancel_requests(id) on delete cascade,
  scope text not null check (scope = 'final_cancel' or scope like 'offer:%'),
  summary text not null,
  screenshot_ref text,
  status approval_status not null default 'pending',
  channel channel_kind,
  requested_at timestamptz not null default now(),
  decided_at timestamptz
);

create table offers (
  id uuid primary key default gen_random_uuid(),
  request_id uuid not null references cancel_requests(id) on delete cascade,
  label text not null,
  price numeric(10,2) not null,
  over_cap boolean not null,
  decision offer_decision not null,
  approval_id uuid references approvals(id),
  check (not (over_cap and decision = 'accepted_within_cap'))
);

create table receipts (
  request_id uuid primary key references cancel_requests(id) on delete cascade,
  service text not null,
  completed_at timestamptz not null,
  steps_taken jsonb not null,
  offers_declined jsonb not null default '[]',
  approval_timestamps jsonb not null default '[]',
  verification_evidence text not null
);

create table playbooks (
  domain text primary key,
  version int not null default 1,
  steps jsonb not null,
  saved_from_request_id uuid references cancel_requests(id),
  verified boolean not null default false
);

create table events (
  id bigint generated always as identity primary key,
  request_id uuid references cancel_requests(id) on delete cascade,
  type text not null check (type in ('step','block','approval_requested','viewer_url','done')),
  payload jsonb not null default '{}',
  created_at timestamptz not null default now()
);

create index on action_log (request_id, step_no);
create index on events (request_id, id);
create index on cancel_requests (subscription_id);

-- RLS: the dashboard uses the anon key and may only read. The agent uses the
-- service-role key, which bypasses RLS. Demo data only (public read).
alter table subscriptions enable row level security;
alter table virtual_cards enable row level security;
alter table cancel_requests enable row level security;
alter table action_log enable row level security;
alter table approvals enable row level security;
alter table offers enable row level security;
alter table receipts enable row level security;
alter table playbooks enable row level security;
alter table events enable row level security;

create policy anon_read on subscriptions for select to anon using (true);
create policy anon_read on virtual_cards for select to anon using (true);
create policy anon_read on cancel_requests for select to anon using (true);
create policy anon_read on action_log for select to anon using (true);
create policy anon_read on approvals for select to anon using (true);
create policy anon_read on offers for select to anon using (true);
create policy anon_read on receipts for select to anon using (true);
create policy anon_read on events for select to anon using (true);
-- playbooks: no anon policy, service role only

alter publication supabase_realtime add table events, subscriptions, cancel_requests;

alter table public.subscriptions
  add column if not exists deals_checked_at timestamptz,
  add column if not exists deals_hash text,
  add column if not exists deals_alerts boolean not null default true;

-- One shared throttle for all API workers, including after a restart.
create table if not exists public.deal_monitor_throttle (
  singleton boolean primary key default true check (singleton),
  last_run_at timestamptz not null default '-infinity'
);
alter table public.deal_monitor_throttle enable row level security;
revoke all on table public.deal_monitor_throttle from public, anon, authenticated;
grant select, update on table public.deal_monitor_throttle to service_role;
insert into public.deal_monitor_throttle (singleton) values (true) on conflict do nothing;

create or replace function public.claim_manual_deal_run()
returns boolean
language sql
set search_path = ''
as $$
  with claimed as (
    update public.deal_monitor_throttle
    set last_run_at = statement_timestamp()
    where singleton and last_run_at <= statement_timestamp() - interval '30 seconds'
    returning singleton
  )
  select exists (select 1 from claimed);
$$;

revoke execute on function public.claim_manual_deal_run() from public, anon, authenticated;
grant execute on function public.claim_manual_deal_run() to service_role;

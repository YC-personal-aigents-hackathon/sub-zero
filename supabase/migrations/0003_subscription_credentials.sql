alter table public.subscriptions
  add column if not exists site_url text,
  add column if not exists login_username text,
  add column if not exists vault_id text,
  add column if not exists credentials_updated_at timestamptz;

-- Keep the existing demo reads while serving login metadata through the agent API.
revoke select on table public.subscriptions from public, anon, authenticated;
grant select (id, user_ref, service, monthly_price, cap, site_domain, adapter, status, created_at)
  on table public.subscriptions to anon, authenticated;

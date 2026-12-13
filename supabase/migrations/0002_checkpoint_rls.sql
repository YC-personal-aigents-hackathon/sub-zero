-- LangGraph PostgresSaver.setup() creates these in public. Keep them off the anon/authenticated data API.
-- Run after the first setup(); direct Postgres and the service role bypass RLS, so the agent is unaffected.
do $$
declare t text;
begin
  foreach t in array array['checkpoints','checkpoint_blobs','checkpoint_writes','checkpoint_migrations'] loop
    if to_regclass('public.' || t) is not null then
      execute format('alter table public.%I enable row level security', t);
    end if;
  end loop;
end $$;

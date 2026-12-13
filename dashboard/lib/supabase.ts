import { createClient } from "@supabase/supabase-js";

// Anon (publishable) key only. The service-role key must never reach the browser.
export const supabase = createClient(
  process.env.NEXT_PUBLIC_SUPABASE_URL ?? "",
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "",
);

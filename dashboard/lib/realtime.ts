"use client";

import type { RealtimePostgresChangesPayload } from "@supabase/supabase-js";
import { useEffect, useEffectEvent } from "react";
import { supabase } from "./supabase";

type TableChange = RealtimePostgresChangesPayload<Record<string, unknown>>;
let nextChannelId = 0;

/** Listen for inserts, updates, and deletes on a public table. */
export function useRealtimeTable(table: string, onChange: (change: TableChange) => void) {
  const notify = useEffectEvent(onChange);

  useEffect(() => {
    let active = true;
    // Each effect owns its channel, including while a previous one is leaving.
    const channel = supabase
      .channel(`table:${table}:${nextChannelId++}`)
      .on("postgres_changes", { event: "*", schema: "public", table }, (change) => {
        if (active) notify(change);
      })
      .subscribe();

    return () => {
      active = false;
      void supabase.removeChannel(channel);
    };
  }, [table]);
}

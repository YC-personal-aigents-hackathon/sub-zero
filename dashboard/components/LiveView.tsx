"use client";

import { useEffect, useState } from "react";
import { httpsUrl, mergeRecentEvents, stepLabel, textField } from "@/lib/format";
import { supabase } from "@/lib/supabase";
import type { EventRow } from "@/lib/types";

const LIVE_TYPES = ["viewer_url", "step", "done"];
const RECENT_LIMIT = 150;

export default function LiveView() {
  const [events, setEvents] = useState<EventRow[]>([]);

  useEffect(() => {
    const controller = new AbortController();

    async function loadRecentEvents() {
      const { data } = await supabase
        .from("events")
        .select("id,request_id,type,payload,created_at")
        .in("type", LIVE_TYPES)
        .order("created_at", { ascending: false })
        .order("id", { ascending: false })
        .limit(RECENT_LIMIT)
        .abortSignal(controller.signal);

      if (!controller.signal.aborted && data) {
        setEvents((previous) => mergeRecentEvents(previous, data, RECENT_LIMIT));
      }
    }

    const channel = supabase
      .channel("dashboard-live-browser")
      .on("postgres_changes", { event: "INSERT", schema: "public", table: "events" }, ({ new: event }) => {
        if (LIVE_TYPES.includes(event.type)) {
          setEvents((previous) => mergeRecentEvents(previous, [event as EventRow], RECENT_LIMIT));
        }
      })
      .subscribe((connection) => {
        if (connection === "SUBSCRIBED" && !controller.signal.aborted) void loadRecentEvents();
      });

    return () => {
      controller.abort();
      void supabase.removeChannel(channel);
    };
  }, []);

  const viewer = events.find((event) => event.type === "viewer_url" && event.request_id);
  if (!viewer || events.some((event) => event.type === "done" && event.request_id === viewer.request_id)) {
    return null;
  }

  const src = httpsUrl(textField(viewer.payload, "url"));
  if (!src) return null;

  const step = events.find((event) => event.type === "step" && event.request_id === viewer.request_id);
  const caption = step ? stepLabel(step.payload) : "Browser opened.";

  return (
    <section aria-labelledby="live-browser-heading" style={{ minWidth: 0 }}>
      <h2 id="live-browser-heading" style={{ marginBottom: 8 }}>Live browser</h2>
      <figure style={{ margin: 0 }}>
        <iframe
          key={viewer.id}
          src={src}
          title="Live view of the agent's browser"
          referrerPolicy="no-referrer"
          style={{
            display: "block",
            width: "100%",
            aspectRatio: "16 / 9",
            border: "1px solid var(--line)",
            borderRadius: "var(--radius)",
            background: "var(--surface)",
          }}
        />
        <figcaption
          className="muted"
          aria-live="polite"
          title={caption}
          style={{ marginTop: 6, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
        >
          {caption}
        </figcaption>
      </figure>
    </section>
  );
}

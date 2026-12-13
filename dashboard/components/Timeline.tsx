"use client";

import { useEffect, useState } from "react";
import { eventLabel, mergeRecentEvents, relativeTime, textField } from "@/lib/format";
import { supabase } from "@/lib/supabase";
import type { EventRow } from "@/lib/types";

const LIMIT = 50;

export default function Timeline() {
  const [events, setEvents] = useState<EventRow[]>([]);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [disconnected, setDisconnected] = useState(false);
  const [now, setNow] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    async function loadRecentEvents() {
      const { data, error } = await supabase
        .from("events")
        .select("id,request_id,type,payload,created_at")
        .order("created_at", { ascending: false })
        .order("id", { ascending: false })
        .limit(LIMIT)
        .abortSignal(controller.signal);

      if (controller.signal.aborted) return;
      if (error) {
        setStatus("error");
        return;
      }
      setEvents((previous) => mergeRecentEvents(previous, data));
      setNow(Date.now());
      setStatus("ready");
    }

    const channel = supabase
      .channel("dashboard-activity")
      .on("postgres_changes", { event: "INSERT", schema: "public", table: "events" }, ({ new: event }) => {
        setEvents((previous) => mergeRecentEvents(previous, [event as EventRow]));
        setNow(Date.now());
      })
      .subscribe((connection) => {
        if (controller.signal.aborted) return;
        setDisconnected(connection !== "SUBSCRIBED");
        // Catch inserts between the initial read and subscription, including after reconnecting.
        if (connection === "SUBSCRIBED") void loadRecentEvents();
      });

    void loadRecentEvents();
    const clock = window.setInterval(() => setNow(Date.now()), 15_000);
    return () => {
      controller.abort();
      window.clearInterval(clock);
      void supabase.removeChannel(channel);
    };
  }, []);

  return (
    <section aria-labelledby="activity-heading" style={{ minWidth: 0 }}>
      <h2 id="activity-heading" style={{ marginBottom: 8 }}>What the agent did</h2>
      {status === "loading" && !events.length && <p className="muted" role="status">Loading activity…</p>}
      {status === "error" && (
        <p className="muted" role="status">Recent activity could not load. Refresh the page to try again.</p>
      )}
      {status !== "error" && disconnected && (
        <p className="muted" role="status">Live activity is disconnected. Refresh the page if updates stop.</p>
      )}
      {status === "ready" && !events.length && (
        <p className="muted">No activity yet. Start a cancellation in chat to see what the agent does.</p>
      )}
      {!!events.length && (
        <ol role="list" style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {events.map((event) => {
            const refused = event.type === "block";
            const rule = refused && (textField(event.payload, "rule_id") ?? textField(event.payload, "rule"));
            const reason = refused && (textField(event.payload, "reason") ?? textField(event.payload, "message"));
            const label = eventLabel(event);
            const color = refused ? "var(--block)"
              : event.type === "approval_requested" ? "var(--pending)"
              : event.type === "done" && label === "Renewal verified off" ? "var(--ok)"
              : "var(--ink)";

            return (
              <li key={event.id} style={{
                borderTop: "1px solid var(--line)",
                borderLeft: refused ? "3px solid var(--block)" : "3px solid transparent",
                padding: "8px 0 8px 10px",
                overflowWrap: "anywhere",
              }}>
                <div style={{ display: "flex", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", columnGap: 12 }}>
                  <span style={{ color, fontWeight: refused ? 700 : 500 }}>{label}</span>
                  <time className="muted" dateTime={event.created_at} style={{ fontSize: 13, whiteSpace: "nowrap" }}>
                    {relativeTime(event.created_at, now)}
                  </time>
                </div>
                {rule && <p style={{ color, fontSize: 13, fontWeight: 600 }}>Rule {rule}</p>}
                {reason && <p style={{ color, fontSize: 14 }}>{reason}</p>}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

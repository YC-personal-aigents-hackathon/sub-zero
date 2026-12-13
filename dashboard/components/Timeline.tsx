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
    <section className="timeline" aria-labelledby="activity-heading">
      <header className="section-heading">
        <p className="eyebrow">Activity</p>
        <h2 id="activity-heading">What the agent did</h2>
      </header>
      {status === "loading" && !events.length && <p className="empty-inline" role="status">Loading activity…</p>}
      {status === "error" && (
        <p className="empty-inline" role="status">Recent activity could not load. Refresh the page to try again.</p>
      )}
      {status !== "error" && disconnected && (
        <p className="empty-inline" role="status">Live activity is disconnected. Refresh the page if updates stop.</p>
      )}
      {status === "ready" && !events.length && (
        <p className="empty-inline">Your agent’s decisions will appear here as they happen.</p>
      )}
      {!!events.length && (
        <ol role="list">
          {events.map((event) => {
            const refused = event.type === "block";
            const rule = refused && (textField(event.payload, "rule_id") ?? textField(event.payload, "rule"));
            const reason = refused && (textField(event.payload, "reason") ?? textField(event.payload, "message"));
            const label = eventLabel(event);
            const state = refused ? "blocked"
              : event.type === "approval_requested" ? "waiting"
              : event.type === "done" && label === "Renewal verified off" ? "verified"
              : undefined;

            return (
              <li key={event.id} data-state={state}>
                <div>
                  <strong>{label}</strong>
                  {rule && <p className="timeline-rule">Rule {rule}</p>}
                  {reason && <p>{reason}</p>}
                </div>
                <time dateTime={event.created_at}>{relativeTime(event.created_at, now)}</time>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

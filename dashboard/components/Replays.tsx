"use client";

import { useEffect, useState } from "react";
import { httpsUrl, outcomeLabel } from "@/lib/format";
import { supabase } from "@/lib/supabase";

type Run = {
  id: string;
  subscription_id: string;
  state: string;
  outcome: string | null;
  started_at: string;
  recording_url?: string | null;
  trace_url?: string | null;
};

type Replay = Run & { service: string };

const runFields = "id,subscription_id,state,outcome,started_at";
const startedAt = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

async function loadRuns(signal: AbortSignal) {
  let urlFields = ["recording_url", "trace_url"];
  while (true) {
    const { data, error } = await supabase
      .from("cancel_requests")
      .select([runFields, ...urlFields].join(","))
      .eq("state", "done")
      .order("started_at", { ascending: false })
      .limit(10)
      .abortSignal(signal)
      .returns<Run[]>();

    if (!error) return data;
    const missing = urlFields.find((field) => error.message.includes(field));
    if (!missing || !["42703", "PGRST204"].includes(error.code)) throw error;

    // Some deployments may apply the replay URL columns separately.
    urlFields = urlFields.filter((field) => field !== missing);
  }
}

export default function Replays() {
  const [runs, setRuns] = useState<Replay[]>([]);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    let currentLoad: AbortController | undefined;
    let mounted = true;

    async function refresh() {
      currentLoad?.abort();
      const controller = new AbortController();
      currentLoad = controller;
      try {
        const rows = await loadRuns(controller.signal);
        const ids = [...new Set(rows.map((run) => run.subscription_id))];
        const services = new Map<string, string>();
        if (ids.length) {
          const { data, error } = await supabase
            .from("subscriptions")
            .select("id,service")
            .in("id", ids)
            .abortSignal(controller.signal);

          if (error) throw error;
          for (const row of data) services.set(row.id, row.service);
        }

        if (controller.signal.aborted) return;
        setRuns(rows.map((run) => ({
          ...run,
          service: services.get(run.subscription_id) ?? "Subscription",
        })));
        setStatus("ready");
      } catch {
        if (!controller.signal.aborted) setStatus("error");
      }
    }

    const channel = supabase
      .channel("dashboard-replays")
      .on("postgres_changes", { event: "*", schema: "public", table: "cancel_requests" }, (change) => {
        const finished = "state" in change.new && change.new.state === "done";
        if (mounted && (finished || change.eventType === "DELETE")) void refresh();
      })
      .subscribe((connection) => {
        if (mounted && connection === "SUBSCRIBED") void refresh();
      });

    void refresh();
    return () => {
      mounted = false;
      currentLoad?.abort();
      void supabase.removeChannel(channel);
    };
  }, []);

  return (
    <section aria-labelledby="replays-heading" style={{ minWidth: 0 }}>
      <h2 id="replays-heading" style={{ marginBottom: 8 }}>Past runs</h2>
      {status === "loading" && <p className="muted" role="status">Loading past runs…</p>}
      {status === "error" && (
        <p className="muted" role="status">Past runs could not load. Refresh the page to try again.</p>
      )}
      {status === "ready" && !runs.length && <p className="muted">No finished runs yet.</p>}
      {!!runs.length && (
        <ul role="list" style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {runs.map((run) => {
            const recording = httpsUrl(run.recording_url);
            const trace = httpsUrl(run.trace_url);

            return (
              <li key={run.id} style={{ borderTop: "1px solid var(--line)", padding: "9px 0", overflowWrap: "anywhere" }}>
                <div style={{ display: "flex", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", columnGap: 12 }}>
                  <h3>{run.service}</h3>
                  <time className="muted" dateTime={run.started_at} style={{ fontSize: 13 }}>
                    {startedAt.format(new Date(run.started_at))}
                  </time>
                </div>
                <p style={{ fontSize: 14, color: run.outcome === "pass" ? "var(--ok)" : "var(--ink)" }}>
                  {outcomeLabel(run.outcome)}
                </p>
                {(recording || trace) && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: "4px 16px", marginTop: 4, fontSize: 14 }}>
                    {recording && <a href={recording} target="_blank" rel="noopener noreferrer">Watch the recording</a>}
                    {trace && <a href={trace} target="_blank" rel="noopener noreferrer">Open the trace</a>}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

"use client";

import { useEffect, useEffectEvent, useState } from "react";
import { mergeRecentEvents } from "./format";
import { supabase } from "./supabase";
import type { CancelRun, EventRow } from "./types";

const requestFields = "id,subscription_id,state,outcome,started_at,ended_at";
const eventFields = "id,request_id,type,payload,created_at";
const pageSize = 250;

async function readPages<T>(
  read: (from: number, to: number) => PromiseLike<{ data: T[] | null; error: unknown }>,
): Promise<T[]> {
  const rows: T[] = [];
  for (let from = 0; ; from += pageSize) {
    const { data, error } = await read(from, from + pageSize - 1);
    if (error) throw error;
    if (!data?.length) return rows;
    rows.push(...data);
    if (data.length < pageSize) return rows;
  }
}

async function readRequests(ids: string[], signal: AbortSignal) {
  let optional = ["recording_url", "trace_url"];
  while (true) {
    try {
      return await readPages<CancelRun>((from, to) => supabase.from("cancel_requests")
        .select([requestFields, ...optional].join(",")).in("subscription_id", ids)
        .order("id").range(from, to).abortSignal(signal).returns<CancelRun[]>());
    } catch (error) {
      // Deployments may receive the optional recording and trace columns separately.
      const { code, message } = error as { code?: string; message?: string };
      const missing = optional.find((field) => message?.includes(field));
      if (!missing || (code !== "42703" && code !== "PGRST204")) throw error;
      optional = optional.filter((field) => field !== missing);
    }
  }
}

export function useWorkflow(subscriptionKey: string, revision: number, refreshLedger: () => void) {
  const [requests, setRequests] = useState<CancelRun[]>([]);
  const [events, setEvents] = useState<EventRow[]>([]);
  const [loadedKey, setLoadedKey] = useState<string>();
  const [failedKey, setFailedKey] = useState<string>();
  const [reconnect, setReconnect] = useState(0);
  const [disconnected, setDisconnected] = useState(false);

  const onRequest = useEffectEvent((change: { new: object; old: object }) => {
    const row = change.new as Partial<CancelRun>;
    const old = change.old as Partial<CancelRun>;
    if (row.subscription_id && subscriptionKey.split(",").includes(row.subscription_id) ||
        old.id && requests.some((request) => request.id === old.id)) {
      setReconnect((value) => value + 1);
      if (row.state === "done" || row.state === "awaiting_approval") refreshLedger();
    }
  });

  const onEvent = useEffectEvent((event: EventRow) => {
    if (event.request_id
      ? requests.some((request) => request.id === event.request_id)
      : typeof event.payload.subscription_id === "string" && subscriptionKey.split(",").includes(event.payload.subscription_id)) {
      setEvents((previous) => mergeRecentEvents(previous, [event]));
      if (!event.request_id || event.type === "done") refreshLedger();
    }
  });

  const onConnection = useEffectEvent((subscribed: boolean) => {
    setDisconnected(!subscribed);
    if (subscribed) refreshLedger();
  });

  useEffect(() => {
    let active = true;
    const channel = supabase.channel("dashboard-workflow")
      .on("postgres_changes", { event: "*", schema: "public", table: "cancel_requests" }, (change) => {
        if (active) onRequest(change);
      })
      .on("postgres_changes", { event: "INSERT", schema: "public", table: "events" }, ({ new: row }) => {
        if (active) onEvent(row as EventRow);
      })
      .subscribe((connection) => {
        if (active) onConnection(connection === "SUBSCRIBED");
      });
    return () => {
      active = false;
      void supabase.removeChannel(channel);
    };
  }, []);

  useEffect(() => {
    if (!subscriptionKey) return;
    const controller = new AbortController();
    const { signal } = controller;
    const ids = subscriptionKey.split(",");

    async function load() {
      try {
        const rows = await readRequests(ids, signal);
        if (signal.aborted) return;
        setRequests(rows);
        const requestIds = rows.map((row) => row.id);
        const batches: string[][] = [];
        for (let index = 0; index < requestIds.length; index += 40) {
          batches.push(requestIds.slice(index, index + 40));
        }
        const records = await Promise.all([
          ...batches.map((batch) => readPages<EventRow>((from, to) => supabase.from("events")
            .select(eventFields).in("request_id", batch).order("id").range(from, to).abortSignal(signal))),
          readPages<EventRow>((from, to) => supabase.from("events").select(eventFields)
            .is("request_id", null).in("payload->>subscription_id", ids)
            .order("id").range(from, to).abortSignal(signal)),
        ]);
        if (signal.aborted) return;
        const runIds = new Set(requestIds);
        setEvents((previous) => mergeRecentEvents(previous.filter((event) => event.request_id
          ? runIds.has(event.request_id)
          : ids.includes(String(event.payload.subscription_id))), records.flat()));
        setLoadedKey(subscriptionKey);
        setFailedKey(undefined);
      } catch {
        if (!signal.aborted) setFailedKey(subscriptionKey);
      }
    }

    void load();
    return () => controller.abort();
  }, [subscriptionKey, revision, reconnect]);

  return {
    requests,
    events,
    disconnected,
    loading: Boolean(subscriptionKey) && loadedKey !== subscriptionKey && failedKey !== subscriptionKey,
    failed: Boolean(subscriptionKey) && failedKey === subscriptionKey,
  };
}

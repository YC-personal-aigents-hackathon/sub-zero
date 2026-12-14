"use client";

import {
  createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode,
} from "react";
import { getLedger } from "@/lib/api";
import { groupRuns } from "@/lib/activity";
import { approvalSummary, usePending, type PendingApproval } from "@/lib/pending";
import { useRealtimeTable } from "@/lib/realtime";
import type { Subscription } from "@/lib/types";
import { useWorkflow } from "@/lib/workflow";
import { useApprovalSync } from "./ApprovalCard";

function useDashboardState() {
  const [subscriptions, setSubscriptions] = useState<Subscription[] | null>(null);
  const [ledgerError, setLedgerError] = useState(false);
  const [revision, setRevision] = useState(0);
  const [chatOpen, setChatOpen] = useState(false);
  const refresh = useCallback(() => setRevision((current) => current + 1), []);
  const { approvals, refusal } = usePending();

  useApprovalSync();
  useRealtimeTable("subscriptions", refresh);

  useEffect(() => {
    window.addEventListener("focus", refresh);
    const timer = window.setInterval(() => { if (document.visibilityState === "visible") refresh(); }, 10_000);
    return () => { window.removeEventListener("focus", refresh); window.clearInterval(timer); };
  }, [refresh]);

  useEffect(() => {
    let current = true;
    void getLedger().then((rows) => {
      if (!current) return;
      setSubscriptions(rows);
      setLedgerError(false);
    }, () => {
      if (current) setLedgerError(true);
    });
    return () => { current = false; };
  }, [revision]);

  const subscriptionKey = subscriptions?.map((row) => row.id).sort().join(",") ?? "";
  const workflow = useWorkflow(subscriptionKey, revision, refresh);

  const runs = useMemo(() => groupRuns(subscriptions ?? [], workflow.requests, workflow.events),
    [subscriptions, workflow.requests, workflow.events]);
  const capEvents = useMemo(() => {
    const ids = new Set(subscriptions?.map((row) => row.id));
    return workflow.events.filter((event) => !event.request_id && ids.has(String(event.payload.subscription_id)));
  }, [subscriptions, workflow.events]);

  function approvalSubscription(approval?: PendingApproval) {
    const requestId = approval?.request_id ?? refusal?.requestId;
    const context = approval ? approval.cancel_requests : refusal?.context;
    const match = context?.subscription_id
      ? subscriptions?.find((row) => row.id === context.subscription_id)
      : runs.find((run) => run.request.id === requestId)?.subscription ??
        subscriptions?.find((row) => row.history?.some((step) => step.request_id === requestId));
    if (match || context?.subscription_id) return match;
    const service = approval ? approvalSummary(approval).service : refusal?.service;
    const candidates = subscriptions?.filter((row) => row.service.toLowerCase() === service?.toLowerCase());
    return candidates?.length === 1 ? candidates[0] : undefined;
  }

  return {
    subscriptions, ledgerError, refresh, approvals, refusal, approvalSubscription, runs, capEvents,
    activityLoading: workflow.loading, activityError: workflow.failed, disconnected: workflow.disconnected,
    chatOpen, setChatOpen,
  };
}

const DashboardContext = createContext<ReturnType<typeof useDashboardState> | null>(null);

export function DashboardProvider({ children }: { children: ReactNode }) {
  const dashboard = useDashboardState();
  return <DashboardContext.Provider value={dashboard}>{children}</DashboardContext.Provider>;
}

export function useDashboard() {
  const dashboard = useContext(DashboardContext);
  if (!dashboard) throw new Error("DashboardProvider is missing");
  return dashboard;
}

"use client";

import Link from "next/link";
import { useState } from "react";
import { blockReason, capEventLabel, dateTime, runOutcome, type ActivityRun } from "@/lib/activity";
import type { EventRow } from "@/lib/types";
import { useDashboard } from "./DashboardProvider";
import { Icon } from "./Icons";
import { RunLinks } from "./Replays";
import Timeline, { PolicyBlock } from "./Timeline";

function RunRow({ run }: { run: ActivityRun }) {
  const blocks = run.events.filter((event) => event.type === "block");
  const uniqueBlocks = [...new Map(blocks.map((event) => {
    const { rule, reason } = blockReason(event);
    return [JSON.stringify([rule, reason]), event];
  })).values()];
  const tone = run.request.outcome === "pass" ? "verified"
    : run.request.state === "awaiting_approval" ? "waiting" : "neutral";
  const stepCount = `${run.stepCount} ${run.stepCount === 1 ? "step" : "steps"}`;
  return (
    <li className="activity-run">
      <details>
        <summary className="activity-summary">
          <span className="activity-run-title">
            <strong>Cancel {run.subscription.service}</strong>
            <span>{stepCount}</span>
          </span>
          <span className="status" data-tone={tone}>{runOutcome(run)}</span>
          <time dateTime={run.updatedAt}>{dateTime.format(new Date(run.updatedAt))}</time>
          <span className="run-chevron"><Icon name="chevron" /></span>
          {!!uniqueBlocks.length && <span className="activity-blocks">
            {uniqueBlocks.map((event) => <PolicyBlock key={event.id} event={event} />)}
          </span>}
        </summary>
        <div className="activity-expanded">
          <Timeline events={run.events} oldestFirst includeBlocks={false} />
          <div className="activity-links">
            <Link href={`/subscriptions/${encodeURIComponent(run.subscription.id)}`}>View subscription <Icon name="arrow" /></Link>
            <RunLinks recording={run.request.recording_url} trace={run.request.trace_url} />
          </div>
        </div>
      </details>
    </li>
  );
}

export default function ActivityPage() {
  const { subscriptions, ledgerError, runs, capEvents, activityLoading, activityError, disconnected, refresh } = useDashboard();
  const [subscriptionId, setSubscriptionId] = useState("");
  const [outcome, setOutcome] = useState("");

  function matchesOutcome(run: ActivityRun) {
    if (!outcome) return true;
    if (outcome === "refused") return run.events.some((event) => event.type === "block");
    if (outcome === "running") return run.request.state === "running" || run.request.state === "verifying";
    if (outcome === "waiting") return run.request.state === "awaiting_approval";
    return run.request.outcome === outcome;
  }

  const entries = [
    ...runs.filter((run) => (!subscriptionId || run.subscription.id === subscriptionId) && matchesOutcome(run))
      .map((run) => ({ date: run.updatedAt, run })),
    ...(!outcome || outcome === "cap" ? capEvents
      .filter((event) => !subscriptionId || event.payload.subscription_id === subscriptionId)
      .map((event): { date: string; event: EventRow } => ({ date: event.created_at, event })) : []),
  ].sort((a, b) => Date.parse(b.date) - Date.parse(a.date));

  return (
    <>
      <header className="page-heading"><h1>Activity</h1></header>
      <div className="activity-filters" role="group" aria-label="Activity filters">
        <div><label htmlFor="activity-subscription">Subscription</label>
          <select className="input" id="activity-subscription" value={subscriptionId} onChange={(event) => setSubscriptionId(event.target.value)}>
            <option value="">All subscriptions</option>
            {subscriptions?.map((row) => <option key={row.id} value={row.id}>{row.service}</option>)}
          </select>
        </div>
        <div><label htmlFor="activity-outcome">Outcome</label>
          <select className="input" id="activity-outcome" value={outcome} onChange={(event) => setOutcome(event.target.value)}>
            <option value="">All outcomes</option>
            <option value="running">In progress</option>
            <option value="waiting">Waiting for your OK</option>
            <option value="pass">Verified</option>
            <option value="refused">Policy refusal</option>
            <option value="stopped_safely">Stopped safely</option>
            <option value="fail">Renewal unverified</option>
            <option value="cap">Cap changed</option>
          </select>
        </div>
      </div>
      {(ledgerError || activityError || disconnected) && (
        <div className="notice" role="status">
          <p>{ledgerError || activityError ? "Some activity couldn’t load." : "Live updates are disconnected."}</p>
          <button className="button-secondary" type="button" onClick={refresh}>Refresh activity</button>
        </div>
      )}
      {(!subscriptions || activityLoading) && !ledgerError && <p className="notice" role="status">Loading activity…</p>}
      {subscriptions && !activityLoading && !activityError && !entries.length && (
        <p className="empty-inline">{subscriptionId || outcome ? "No activity matches these filters." : "Activity will appear here after your first run or cap change."}</p>
      )}
      {!!entries.length && (
        <ul className="activity-list" aria-label="Activity by run">
          {entries.map((entry) => {
            if ("run" in entry) return <RunRow key={entry.run.request.id} run={entry.run} />;
            const subscription = subscriptions?.find((row) => row.id === entry.event.payload.subscription_id);
            return (
              <li key={entry.event.id} className="activity-summary cap-change">
                <span className="activity-run-title">
                  <strong>{capEventLabel(entry.event)}</strong>
                  {subscription && <Link href={`/subscriptions/${encodeURIComponent(subscription.id)}`}>{subscription.service}</Link>}
                </span>
                <time dateTime={entry.date}>{dateTime.format(new Date(entry.date))}</time>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

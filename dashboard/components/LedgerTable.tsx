"use client";

import Link from "next/link";
import { capEventLabel, dateTime, money, runOutcome } from "@/lib/activity";
import { isOverCap } from "@/lib/pending";
import { useDashboard } from "./DashboardProvider";
import { Icon } from "./Icons";
import { CapMeter, SubscriptionStatus } from "./SubscriptionFacts";

export default function LedgerTable() {
  const { subscriptions, ledgerError, refresh, runs, capEvents, approvals, approvalSubscription, setChatOpen } = useDashboard();
  const waiting = new Set(subscriptions?.filter((row) => row.status === "cancel-pending").map((row) => row.id));
  for (const approval of approvals) {
    if (isOverCap(`${approval.scope} ${approval.summary}`)) continue;
    const subscription = approvalSubscription(approval);
    if (subscription) waiting.add(subscription.id);
  }

  return (
    <>
      <header className="page-heading">
        <h1>Subscriptions</h1>
        {subscriptions && <p>{subscriptions.length} tracked <span aria-hidden="true">·</span> {waiting.size} waiting for your OK</p>}
      </header>
      {ledgerError && <div className="notice" role="status">
        <p>Couldn’t {subscriptions ? "refresh" : "load"} your subscriptions.</p>
        <button className="button-secondary" type="button" onClick={refresh}>Try again</button>
      </div>}
      {!subscriptions && !ledgerError && <p className="notice" role="status">Loading your subscriptions…</p>}
      {subscriptions?.length === 0 && !ledgerError && (
        <section className="empty-state">
          <h2>No subscriptions tracked yet</h2>
          <p>Open chat and say “Track IronGym, $40 a month, cap $20”.</p>
          <button className="button" type="button" onClick={() => setChatOpen(true)}><Icon name="chat" /> Open chat</button>
        </section>
      )}
      {!!subscriptions?.length && (
        <div className="ledger">
          <div className="ledger-columns" aria-hidden="true">
            <span>Service</span><span>Monthly price</span><span>Spending cap</span><span>Status</span><span>Last activity</span>
          </div>
          <ul className="ledger-list" aria-label="Tracked subscriptions">
            {subscriptions.map((subscription) => {
              const latestRun = runs.find((run) => run.subscription.id === subscription.id);
              const latestCap = capEvents.find((event) => event.payload.subscription_id === subscription.id);
              const capIsLatest = latestCap && (!latestRun || Date.parse(latestCap.created_at) > Date.parse(latestRun.updatedAt));
              const latestAction = subscription.history?.reduce<(typeof subscription.history)[number] | undefined>(
                (latest, step) => !latest || Date.parse(step.created_at) > Date.parse(latest.created_at) ? step : latest,
                undefined,
              );
              const date = (capIsLatest ? latestCap.created_at : latestRun?.updatedAt) ?? latestAction?.created_at;
              const label = capIsLatest ? capEventLabel(latestCap)
                : latestRun?.request.outcome === "pass" ? "Renewal is off"
                : latestRun ? runOutcome(latestRun)
                : subscription.status === "cancelled" ? "Renewal is off"
                : latestAction?.policy_result === "block" ? "Action refused"
                : latestAction ? "Site activity recorded" : "No activity yet";
              return (
                <li key={subscription.id}>
                  <Link className="ledger-row" href={`/subscriptions/${encodeURIComponent(subscription.id)}`}>
                    <span className="ledger-service">
                      <span className="service-name">{subscription.service}</span>
                      <span className="login-indicator" data-saved={Boolean(subscription.has_credentials)}>
                        {subscription.has_credentials ? "Login saved" : "Add login"}
                      </span>
                    </span>
                    <span className="monthly-price">{money.format(subscription.monthly_price)} <small>/ month</small></span>
                    <CapMeter subscription={subscription} />
                    <SubscriptionStatus status={subscription.status} />
                    <span className="last-activity">
                      <strong>{label}</strong>
                      {date && <time dateTime={date}>{dateTime.format(new Date(date))}</time>}
                    </span>
                    <span className="row-arrow"><Icon name="arrow" /></span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </>
  );
}

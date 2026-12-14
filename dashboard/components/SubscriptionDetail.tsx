"use client";

import Link from "next/link";
import { use } from "react";
import { capEventLabel, money } from "@/lib/activity";
import ApprovalCard from "./ApprovalCard";
import { useDashboard } from "./DashboardProvider";
import { Icon } from "./Icons";
import Replays from "./Replays";
import SpendingCapControl from "./SpendingCapControl";
import SubscriptionLogin from "./SubscriptionLogin";
import { CapMeter, SubscriptionStatus } from "./SubscriptionFacts";
import Timeline from "./Timeline";

export default function SubscriptionDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const dashboard = useDashboard();
  const { subscriptions, ledgerError, refresh } = dashboard;
  const subscription = subscriptions?.find((row) => row.id === id);
  const runs = dashboard.runs.filter((run) => run.subscription.id === id);
  const capChanges = dashboard.capEvents.filter((event) => event.payload.subscription_id === id);
  const events = [...runs.flatMap((run) => run.events), ...capChanges.map((event) => ({
    ...event, payload: { message: capEventLabel(event) },
  }))].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) || b.id - a.id);
  const approvals = dashboard.approvals.filter((approval) => dashboard.approvalSubscription(approval)?.id === id);
  const failed = ledgerError || dashboard.activityError;

  return (
    <>
      <Link className="back-link" href="/"><Icon name="back" /> All subscriptions</Link>
      {failed && <div className="notice" role="status">
        <p>Some subscription information couldn’t load.</p>
        <button className="button-secondary" type="button" onClick={refresh}>Try again</button>
      </div>}
      {!subscriptions && !ledgerError && <p role="status">Loading subscription…</p>}
      {subscriptions && !subscription && <h1>Subscription not found</h1>}
      {subscription && (
        <>
          <header className="page-heading detail-heading">
            <div>
              <h1>{subscription.service}</h1>
              <div className="detail-status">
                <SubscriptionStatus status={subscription.status} />
                <a href="#subscription-login">Manage login</a>
              </div>
            </div>
            <div>
              <p className="detail-price"><strong>{money.format(subscription.monthly_price)}</strong> / month</p>
              <CapMeter subscription={subscription} />
              <SpendingCapControl key={subscription.cap} subscription={subscription} onChange={refresh} />
            </div>
          </header>
          {!!approvals.length && <div className="detail-approvals">
            {approvals.map((approval) => <ApprovalCard key={approval.id} approval={approval} subscription={subscription} onChange={refresh} />)}
          </div>}
          {!approvals.length && subscription.status === "cancel-pending" && (
            <p className="notice" role="status">
              {dashboard.disconnected ? "Waiting for a connection to load the approval." : "Waiting for the approval details."}
            </p>
          )}
          {dashboard.activityLoading && <p className="notice" role="status">Loading subscription activity…</p>}
          <div className="detail-grid">
            <section aria-labelledby="subscription-timeline">
              <h2 id="subscription-timeline">Activity timeline</h2>
              {!!events.length ? <Timeline events={events} /> : !dashboard.activityLoading && <p className="empty-inline">No activity for this subscription yet.</p>}
            </section>
            <section aria-labelledby="subscription-runs">
              <h2 id="subscription-runs">Past runs</h2>
              {(!dashboard.activityLoading || runs.some((run) => run.request.state === "done")) &&
                <Replays runs={runs.filter((run) => run.request.state === "done")} />}
            </section>
          </div>
          <SubscriptionLogin key={subscription.id} subscription={subscription} onChange={refresh} />
        </>
      )}
    </>
  );
}

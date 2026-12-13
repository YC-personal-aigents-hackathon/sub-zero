"use client";

import { useCallback, useEffect, useState } from "react";
import { getLedger } from "@/lib/api";
import { useRealtimeTable } from "@/lib/realtime";
import type { ActionLogRow, Subscription, SubStatus } from "@/lib/types";

const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  trailingZeroDisplay: "stripIfInteger",
});

const statuses: Record<SubStatus, string> = {
  active: "Active",
  "cancel-pending": "Waiting for your OK",
  cancelled: "Cancelled",
};

const actions: Readonly<Partial<Record<string, string>>> = {
  accept: "Accept an offer",
  accept_offer: "Accept an offer",
  back: "Go back a page",
  check: "Change a checkbox",
  click: "Click a page control",
  confirm_cancel: "Confirm cancellation",
  fill: "Fill in a field",
  goto: "Open a page",
  invalid: "Interpret an instruction",
  navigate: "Open a page",
  offer: "Proceed with an offer",
  pay: "Make a payment",
  press: "Press a key",
  scroll_down: "Scroll down",
  scroll_up: "Scroll up",
  select: "Choose an option",
  upgrade: "Upgrade the plan",
  wait: "Wait for the page",
};

function decisionLabel(row: ActionLogRow) {
  if (row.policy_result === "allow") return "Allowed";
  if (row.policy_result === "needs_approval") return "Asked you first";

  switch (row.rule_id) {
    case "P1":
      return /invalid|ambiguous/i.test(row.reason ?? "")
        ? "Blocked: price or cap unclear (P1)"
        : "Blocked: over your cap (P1)";
    case "P4":
      return "Blocked: destination could not be verified (P4)";
    default:
      return row.rule_id ? `Blocked (${row.rule_id})` : "Blocked";
  }
}

function SubscriptionRow({ subscription }: { subscription: Subscription }) {
  const { service, monthly_price: price, cap, status, history = [] } = subscription;
  const overCap = price > cap;
  const scale = Math.max(price, cap, 0.01) / 0.9;
  const recentActions = [...history].sort((a, b) => b.id - a.id).slice(0, 8);

  return (
    <li className="ledger-row">
      <header className="ledger-row-header" data-has-history={recentActions.length > 0}>
        <div className="ledger-service">
          <h3>{service}</h3>
          <p>{money.format(price)} monthly plan</p>
        </div>
        <span className="ledger-status" data-status={status}>{statuses[status]}</span>
      </header>
      <div className="ledger-meter-area">
        <div className="ledger-meter-labels" aria-hidden="true">
          <span>Monthly price</span>
          <span>Hard cap</span>
        </div>
        <div className="ledger-meter" aria-hidden="true">
          <span className="ledger-fill" data-over={overCap} style={{ width: `${(price / scale) * 100}%` }} />
          <span className="ledger-cap" style={{ left: `${(cap / scale) * 100}%` }} />
        </div>
        <p className="ledger-amounts">
          <strong>{money.format(price)} a month</strong>, {money.format(cap)} cap
          {overCap && <span className="ledger-over">, {money.format(price - cap)} over</span>}
        </p>
      </div>
      {recentActions.length > 0 && (
        <details className="ledger-history">
          <summary>
            <span className="sr-only">Recent actions for {service}</span>
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
              <path d="m5 6 3 3 3-3" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.7" />
            </svg>
          </summary>
          <ul role="list" className="ledger-actions">
            {recentActions.map((row) => (
              <li key={row.id}>
                <span><span className="sr-only">Step {row.step_no}. </span>{Object.hasOwn(actions, row.action.kind) ? actions[row.action.kind] : "Try a site action"}</span>
                <span className="ledger-decision" data-result={row.policy_result}>{decisionLabel(row)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}

export default function LedgerTable() {
  const [{ rows, failed }, setLedger] = useState<{ rows: Subscription[] | null; failed: boolean }>({
    rows: null,
    failed: false,
  });
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision((current) => current + 1), []);

  useRealtimeTable("subscriptions", refresh);

  useEffect(() => {
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, [refresh]);

  useEffect(() => {
    let current = true;
    getLedger().then(
      (rows) => {
        if (current) setLedger({ rows, failed: false });
      },
      () => {
        if (current) setLedger((previous) => ({ ...previous, failed: true }));
      },
    );
    return () => {
      current = false;
    };
  }, [revision]);

  return (
    <section className="subscription-ledger" aria-labelledby="subscription-ledger-heading">
      <header className="section-heading section-heading-row">
        <div>
          <p className="eyebrow">Hard limits</p>
          <h2 id="subscription-ledger-heading">Ledger</h2>
        </div>
        {!!rows?.length && <span className="ledger-count">{rows.length} {rows.length === 1 ? "subscription" : "subscriptions"}</span>}
      </header>
      {failed && (
        <div className="ledger-notice">
          <p role="status" className="muted">
            {rows === null
              ? "Couldn’t load your subscriptions. Try again."
              : "Couldn’t refresh your subscriptions. Try again to see any changes."}
          </p>
          <button type="button" className="ledger-retry" onClick={refresh}>Try again</button>
        </div>
      )}
      {rows === null && !failed && (
        <p role="status" className="ledger-notice muted">Loading your subscriptions…</p>
      )}
      {rows?.length === 0 && !failed && (
        <div className="ledger-notice">
          <h3>No subscriptions tracked yet.</h3>
          <p>Tell the agent in chat, for example, “Track IronGym, $40 a month, cap $20.”</p>
        </div>
      )}
      {rows && rows.length > 0 && (
        <ul role="list" className="ledger-subscriptions">
          {rows.map((subscription) => <SubscriptionRow key={subscription.id} subscription={subscription} />)}
        </ul>
      )}
    </section>
  );
}

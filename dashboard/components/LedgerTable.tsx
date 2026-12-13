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
      <header className="ledger-row-header">
        <h3>{service}</h3>
        <span className="ledger-status" data-status={status}>{statuses[status]}</span>
      </header>
      {/* The text above the bar gives the exact values to assistive technology. */}
      <p className="ledger-amounts">
        <strong>{money.format(price)}</strong> a month, {money.format(cap)} cap
        {overCap && <span className="ledger-over">, {money.format(price - cap)} over</span>}
      </p>
      <div className="ledger-meter" aria-hidden="true">
        <span className="ledger-fill" data-over={overCap} style={{ width: `${(price / scale) * 100}%` }} />
        <span className="ledger-cap" style={{ left: `${(cap / scale) * 100}%` }} />
      </div>
      {recentActions.length > 0 && (
        <details className="ledger-history">
          <summary>Recent actions<span className="ledger-sr-only"> for {service}</span></summary>
          <ul role="list" className="ledger-actions">
            {recentActions.map((row) => (
              <li key={row.id}>
                <span className="muted">Step {row.step_no}</span>
                <span>{Object.hasOwn(actions, row.action.kind) ? actions[row.action.kind] : "Try a site action"}</span>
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
    <section className="panel subscription-ledger" aria-labelledby="subscription-ledger-heading">
      <h2 id="subscription-ledger-heading">Your subscriptions</h2>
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
        <p className="ledger-notice muted">
          No subscriptions tracked yet. Tell the agent in chat, for example: Track IronGym, $40 a month, cap $20.
        </p>
      )}
      {rows && rows.length > 0 && (
        <ul role="list" className="ledger-subscriptions">
          {rows.map((subscription) => <SubscriptionRow key={subscription.id} subscription={subscription} />)}
        </ul>
      )}
      <style>{`
        .subscription-ledger { min-width: 0; overflow-wrap: anywhere; }
        .ledger-notice { margin-top: 12px; }
        .ledger-retry {
          margin-top: 8px;
          min-height: 36px;
          padding: 4px 10px;
          color: var(--accent);
          border: 1px solid var(--line);
          border-radius: var(--radius);
          background: var(--surface);
          cursor: pointer;
        }
        .ledger-subscriptions, .ledger-actions { list-style: none; margin: 0; padding: 0; }
        .ledger-row { border-top: 1px solid var(--line); margin-top: 14px; padding-top: 14px; }
        .ledger-row-header {
          display: flex;
          justify-content: space-between;
          align-items: baseline;
          flex-wrap: wrap;
          column-gap: 16px;
        }
        .ledger-row-header h3 { font-size: 17px; }
        .ledger-status { color: var(--muted); font-size: 13px; font-weight: 600; }
        .ledger-status[data-status="cancel-pending"],
        .ledger-decision[data-result="needs_approval"] { color: var(--pending); }
        .ledger-status[data-status="cancelled"] { color: var(--ok); }
        .ledger-amounts {
          color: var(--muted);
          margin-top: 4px;
          font-size: 14px;
          font-variant-numeric: tabular-nums;
        }
        .ledger-amounts strong { color: var(--ink); }
        .ledger-over, .ledger-decision[data-result="block"] { color: var(--block); font-weight: 600; }
        .ledger-meter {
          position: relative;
          height: 6px;
          margin: 12px 0 8px;
          border-radius: 2px;
          background: var(--accent-soft);
        }
        .ledger-fill {
          display: block;
          height: 100%;
          border-radius: 2px;
          background: var(--accent);
        }
        .ledger-fill[data-over="true"] { background: var(--block); }
        .ledger-cap {
          position: absolute;
          top: -4px;
          bottom: -4px;
          width: 4px;
          transform: translateX(-50%);
          background: var(--ink);
          border-inline: 1px solid var(--surface);
        }
        .ledger-history { margin-top: 6px; font-size: 13px; }
        .ledger-history summary {
          width: fit-content;
          padding-block: 8px;
          color: var(--accent);
          font-weight: 600;
          cursor: pointer;
        }
        .ledger-actions { margin-top: 2px; }
        .ledger-actions li {
          display: grid;
          grid-template-columns: max-content minmax(0, 1fr);
          gap: 2px 12px;
          padding-block: 7px;
          border-top: 1px solid var(--line);
        }
        .ledger-decision { grid-column: 2; color: var(--muted); }
        .ledger-sr-only {
          position: absolute;
          width: 1px;
          height: 1px;
          overflow: hidden;
          clip-path: inset(50%);
          white-space: nowrap;
        }
      `}</style>
    </section>
  );
}

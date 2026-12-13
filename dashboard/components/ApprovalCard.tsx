"use client";

import Image from "next/image";
import { useEffect, useState, type FormEvent } from "react";
import { decide, getLedger, sendCapChange } from "@/lib/api";
import { approvalSummary, getPending, isOverCap, publishMessage, publishReply, setPending, usePending, type PendingApproval } from "@/lib/pending";
import { supabase } from "@/lib/supabase";
import type { Subscription } from "@/lib/types";

const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const validAmount = /^\d{1,8}(?:\.\d{1,2})?$/;

export default function ApprovalCard() {
  const { approvals, refusal } = usePending();
  const approval = approvals[0];

  useEffect(() => {
    let active = true;
    let sequence = 0;
    async function refresh() {
      const read = ++sequence;
      const previous = getPending().approvals;
      const { data, error } = await supabase
        .from("approvals")
        .select("*, cancel_requests(subscription_id, subscriptions(user_ref))")
        .eq("status", "pending")
        .order("requested_at");
      if (!active || read !== sequence || error) return;
      if (previous !== getPending().approvals) {
        void refresh();
        return;
      }
      const rows = data as PendingApproval[];
      const selected = rows.find((row) => row.id === previous[0]?.id);
      setPending({ approvals: selected ? [selected, ...rows.filter((row) => row.id !== selected.id)] : rows });
    }

    const updates = supabase.channel("dashboard-chat-approvals")
      .on("postgres_changes", { event: "*", schema: "public", table: "approvals" }, () => void refresh())
      // The base schema publishes workflow events, but does not publish approvals.
      .on("postgres_changes", { event: "INSERT", schema: "public", table: "events" }, ({ new: row }) => {
        if (row.type === "approval_requested" || row.type === "done") void refresh();
      })
      .on("postgres_changes", { event: "UPDATE", schema: "public", table: "cancel_requests" }, ({ new: row }) => {
        if (row.state === "awaiting_approval" || row.state === "done") void refresh();
      })
      .subscribe((status) => { if (status === "SUBSCRIBED") void refresh(); });
    void refresh();
    return () => {
      active = false;
      void supabase.removeChannel(updates);
    };
  }, []);

  if (!approval && !refusal) return null;
  return <ApprovalDetails key={approval?.id ?? refusal?.requestId ?? refusal?.text} approval={approval} />;
}

function ApprovalDetails({ approval }: { approval?: PendingApproval }) {
  const { refusal, progress } = usePending();
  const [subscription, setSubscription] = useState<Subscription>();
  const [amount, setAmount] = useState("");
  const [error, setError] = useState("");
  const summary = approvalSummary(approval);
  const serviceHint = summary.service ?? (!approval ? refusal?.service : undefined);
  const requestId = approval?.request_id ?? refusal?.requestId;
  const context = approval ? approval.cancel_requests : refusal?.context;
  const subscriptionId = context?.subscription_id;
  const service = subscription?.service ?? serviceHint;
  const blocked = approval ? isOverCap(`${approval.scope} ${approval.summary}`) : !!refusal;
  const offer = approval?.scope.startsWith("offer:") ?? false;
  const screenshot = approval?.screenshot_ref;

  useEffect(() => {
    let active = true;
    void getLedger().then((rows) => {
      if (!active) return;
      const match = subscriptionId
        ? rows.find((row) => row.id === subscriptionId)
        : rows.find((row) => requestId && row.history?.some((step) => step.request_id === requestId));
      // Phone and web can track separate subscriptions with the same service name.
      const byName = rows.filter((row) => row.service.toLowerCase() === serviceHint?.toLowerCase());
      setSubscription(match ?? (byName.length === 1 ? byName[0] : undefined));
    }).catch(() => { /* Price and cap are optional when the ledger is unavailable. */ });
    return () => { active = false; };
  }, [requestId, serviceHint, subscriptionId]);

  async function choose(decision: "approved" | "declined") {
    if (!approval || blocked || getPending().progress) return;
    setError("");
    setPending({ progress: decision === "approved" ? "Sending your approval and checking the site." : "Sending your decision." });
    try {
      const reply = await decide(approval.id, decision);
      publishReply({ ...reply, request_id: reply.request_id ?? approval.request_id });
    } catch (failure) {
      if (failure instanceof Error && /already decided|not awaiting approval/i.test(failure.message)) {
        setPending({ approvals: getPending().approvals.filter((row) => row.id !== approval.id) });
        publishMessage("agent", "That approval was already handled. Ask for an update to check its status.");
      } else {
        setError("Couldn't send your decision. Check your connection and try again.");
      }
    } finally {
      setPending({ progress: null });
    }
  }

  async function changeCap(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!blocked || !service || getPending().progress) return;
    const entered = amount.trim();
    if (!validAmount.test(entered)) {
      setError("Enter a dollar amount with up to two decimal places.");
      return;
    }
    if (subscription && Number(entered) <= Number(subscription.cap)) {
      setError("Enter an amount above your current cap.");
      return;
    }
    const text = `Set my ${service} cap to $${entered}`;
    setError("");
    setPending({ progress: "Updating your spending cap." });
    publishMessage("user", text);
    try {
      publishReply(await sendCapChange(text, context?.subscriptions?.user_ref), approval ? undefined : refusal ?? undefined);
    } catch {
      setError("Couldn't set your cap. Check your connection and try again.");
    } finally {
      setPending({ progress: null });
    }
  }

  return (
    <section className={`subzero-approval${blocked ? " subzero-approval-blocked" : ""}`} aria-labelledby="subzero-approval-heading">
      <h2 id="subzero-approval-heading">{blocked ? "Offer refused" : "Waiting for your OK"}</h2>
      {blocked ? (
        <>
          <p>The spending cap is a hard limit. The offer was refused.</p>
          {!service && <p>To raise it, send “Set my [subscription name] cap to [amount]” in chat.</p>}
        </>
      ) : (
        <>
          <p>{offer ? `Review the ${service ? `${service} ` : ""}offer before accepting it.` : `Approve to cancel ${service ?? "this subscription"} and turn off renewal.`}</p>
          {summary.detail && <p>{summary.detail}</p>}
        </>
      )}
      {subscription && (
        <dl>
          <div><dt>Monthly price</dt><dd>{dollars.format(subscription.monthly_price)}</dd></div>
          <div><dt>Spending cap</dt><dd>{dollars.format(subscription.cap)}</dd></div>
        </dl>
      )}
      {screenshot && /^https?:\/\//i.test(screenshot) && (
        <Image className="subzero-approval-screenshot" src={screenshot} alt="Site at the approval step" width={640} height={400} unoptimized />
      )}
      {error && <p className="subzero-approval-error" role="alert">{error}</p>}
      {blocked && service && (
        <form onSubmit={changeCap}>
          <label htmlFor="subzero-new-cap">New {service} cap in dollars</label>
          <div className="subzero-approval-controls">
            <input
              id="subzero-new-cap"
              type="text"
              inputMode="decimal"
              autoComplete="off"
              disabled={!!progress}
              value={amount}
              onChange={(event) => setAmount(event.target.value)}
            />
            <button type="submit" disabled={!!progress || !amount.trim()}>Set cap</button>
          </div>
        </form>
      )}
      {!blocked && (
        <div className="subzero-approval-controls">
          <button type="button" disabled={!!progress} onClick={() => void choose("approved")}>Approve</button>
          <button type="button" disabled={!!progress} onClick={() => void choose("declined")}>Decline</button>
        </div>
      )}
      <style>{`
        .subzero-approval {
          min-width: 0;
          overflow-wrap: anywhere;
          padding: 14px 0 0;
          border-top: 2px solid var(--pending);
        }
        .subzero-approval-blocked { border-color: var(--block); }
        .subzero-approval h2 { color: var(--pending); }
        .subzero-approval-blocked h2 { color: var(--block); }
        .subzero-approval p { margin-top: 6px; }
        .subzero-approval dl {
          display: flex;
          flex-wrap: wrap;
          gap: 8px 28px;
          margin: 12px 0 0;
        }
        .subzero-approval dt { color: var(--muted); font-size: 13px; }
        .subzero-approval dd { margin: 0; font-weight: 600; }
        .subzero-approval-screenshot {
          display: block;
          height: auto;
          max-width: 100%;
          margin-top: 12px;
          border: 1px solid var(--line);
          border-radius: var(--radius);
        }
        .subzero-approval-error { font-weight: 600; }
        .subzero-approval-controls { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
        .subzero-approval label { display: block; font-size: 13px; font-weight: 600; margin-top: 12px; }
        .subzero-approval form .subzero-approval-controls { margin-top: 4px; }
        .subzero-approval input {
          flex: 1 1 100px;
          min-width: 0;
          border: 1px solid var(--muted);
          border-radius: var(--radius);
          background: var(--surface);
          color: var(--ink);
          font: inherit;
          padding: 8px 10px;
        }
        .subzero-approval button {
          min-height: 44px;
          padding: 8px 14px;
          border: 1px solid var(--accent);
          border-radius: var(--radius);
          background: var(--accent);
          color: var(--surface);
        }
        .subzero-approval button + button {
          background: transparent;
          border-color: var(--muted);
          color: var(--ink);
        }
        .subzero-approval button:not(:disabled) { cursor: pointer; }
        .subzero-approval button:disabled { background: transparent; color: var(--muted); border-color: var(--line); }
      `}</style>
    </section>
  );
}

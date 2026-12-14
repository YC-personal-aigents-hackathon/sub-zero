"use client";

import Image from "next/image";
import { useEffect, useId, useState, type FormEvent } from "react";
import { decide, sendCapChange, userId } from "@/lib/api";
import { approvalSummary, getPending, isOverCap, publishMessage, publishReply, setPending, usePending, type PendingApproval } from "@/lib/pending";
import { httpUrl } from "@/lib/format";
import { money } from "@/lib/activity";
import { supabase } from "@/lib/supabase";
import type { Subscription } from "@/lib/types";

const validAmount = /^\d{1,8}(?:\.\d{1,2})?$/;

export function useApprovalSync() {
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
      // Only this browser's approvals: another visitor's pending cancel is never shown or approvable here.
      const rows = (data as PendingApproval[]).filter((row) => row.cancel_requests?.subscriptions?.user_ref === userId());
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
}

export default function ApprovalCard({
  approval, subscription, onChange,
}: {
  approval?: PendingApproval;
  subscription?: Subscription;
  onChange: () => void;
}) {
  const { refusal, progress } = usePending();
  const headingId = useId();
  const amountId = useId();
  const [amount, setAmount] = useState("");
  const [error, setError] = useState("");
  const summary = approvalSummary(approval);
  const serviceHint = summary.service ?? (!approval ? refusal?.service : undefined);
  const context = approval ? approval.cancel_requests : refusal?.context;
  const service = subscription?.service ?? serviceHint;
  const blocked = approval ? isOverCap(`${approval.scope} ${approval.summary}`) : !!refusal;
  const offer = approval?.scope.startsWith("offer:") ?? false;
  const screenshot = httpUrl(approval?.screenshot_ref);

  async function choose(decision: "approved" | "declined") {
    if (!approval || blocked || getPending().progress) return;
    setError("");
    setPending({ progress: decision === "approved" ? "Sending your approval and checking the site." : "Sending your decision." });
    try {
      const reply = await decide(approval.id, decision, context?.subscription_id);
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
      onChange();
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
      publishReply(await sendCapChange(text, context?.subscriptions?.user_ref ?? userId(), context?.subscription_id), approval ? undefined : refusal ?? undefined);
    } catch {
      setError("Couldn't set your cap. Check your connection and try again.");
    } finally {
      setPending({ progress: null });
      onChange();
    }
  }

  return (
    <section className="approval" data-tone={blocked ? "blocked" : "waiting"} aria-labelledby={headingId}>
      <p className="approval-label">{blocked ? "Blocked by your cap" : "Your OK is needed"}</p>
      <h3 id={headingId}>
        {blocked ? "Offer refused" : offer ? "Review this offer" : `Cancel ${service ?? "this subscription"}?`}
      </h3>
      {blocked ? (
        <>
          <p className="approval-copy">
            {(!approval && refusal?.text) || summary.detail || "Your spending cap is a hard limit. Subzero cannot accept this offer."}
          </p>
          <p className="approval-copy">The spending cap is a hard limit. {service ? "Use the field below to raise it." : "To raise it, send “Set my [service] cap to [amount]” in chat."}</p>
        </>
      ) : (
        <p className="approval-copy">
          {summary.detail || (offer ? "Review the offer before accepting it." : "Approve to cancel and turn off renewal.")}
        </p>
      )}
      {subscription && (
        <dl className="approval-values">
          <div><dt>Current price</dt><dd>{money.format(subscription.monthly_price)} a month</dd></div>
          <div><dt>Your cap</dt><dd>{money.format(subscription.cap)}</dd></div>
        </dl>
      )}
      {screenshot && (
        <Image className="approval-screenshot" src={screenshot} alt="Site at the approval step" width={640} height={400} unoptimized />
      )}
      {error && <p className="approval-error" role="alert">{error}</p>}
      {blocked && service && (
        <form onSubmit={changeCap}>
          <label htmlFor={amountId}>New {service} cap in dollars</label>
          <div className="approval-controls">
            <input
              className="input"
              id={amountId}
              type="text"
              inputMode="decimal"
              autoComplete="off"
              disabled={!!progress}
              value={amount}
              onChange={(event) => setAmount(event.target.value)}
            />
            <button className="button" type="submit" disabled={!!progress || !amount.trim()}>Set cap</button>
          </div>
        </form>
      )}
      {!blocked && (
        <div className="approval-controls">
          <button className="button" type="button" disabled={!!progress} onClick={() => void choose("approved")}>Approve</button>
          <button className="button-secondary" type="button" disabled={!!progress} onClick={() => void choose("declined")}>Decline</button>
        </div>
      )}
    </section>
  );
}

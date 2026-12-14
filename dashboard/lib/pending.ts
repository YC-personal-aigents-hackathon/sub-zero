"use client";

import { useSyncExternalStore } from "react";
import type { Approval, ChatReply } from "./types";

export type Message = { role: "agent" | "user"; text: string; requestId?: string; secureLink?: string };
type RequestContext = { subscription_id: string; subscriptions: { user_ref: string } | null };
export type PendingApproval = Approval & { cancel_requests?: RequestContext | null };
type Refusal = { requestId: string | null; text: string; service?: string; context?: RequestContext | null };
type PendingState = {
  approvals: PendingApproval[];
  refusal: Refusal | null;
  progress: string | null;
};

const initial: PendingState = { approvals: [], refusal: null, progress: null };
let state = initial;
const listeners = new Set<() => void>();
const messageListeners = new Set<(message: Message) => void>();

export function getPending() {
  return state;
}

export function setPending(update: Partial<PendingState>) {
  state = { ...state, ...update };
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function usePending() {
  return useSyncExternalStore(subscribe, getPending, () => initial);
}

export function subscribeMessages(listener: (message: Message) => void) {
  messageListeners.add(listener);
  return () => { messageListeners.delete(listener); };
}

export function publishMessage(role: Message["role"], text: string, requestId?: string, secureLink?: string) {
  messageListeners.forEach((listener) => listener({ role, text, requestId, secureLink }));
}

export function isOverCap(text: string) {
  return /\bover[-\s]+(?:(?:the|your|spending|hard)\s+)*cap\b|\b(?:exceed(?:s|ed|ing)?|above)\b.{0,90}?\bcap\b/i.test(text.replaceAll("_", " "));
}

export function approvalSummary(approval?: Approval) {
  const summary = approval?.summary.trim().replace(/\s*Reply YES[.!]?$/i, "") ?? "";
  const [, service, action] = summary.match(/^Cancel (.+?)\?\s*([\s\S]*)$/i) ?? [];
  // Production summaries can include a browser instruction such as "Click B2."
  const detail = action ?? summary;
  const offerService = summary.match(/^(.+?) offers \$/i)?.[1];
  return { service: service ?? offerService, detail: /^(?:click|tap|press|select)\b/i.test(detail) ? "" : detail };
}

export function publishReply(reply: ChatReply, clearedRefusal?: Refusal) {
  const approval = reply.pending_approval;
  const requestId = approval?.request_id ?? reply.request_id;
  const secureLink = reply.reply.match(/https?:\/\/[^\s]+\/subscriptions\/[A-Za-z0-9_-]+#login_token=[A-Za-z0-9_-]+/)?.[0];
  const agentText = secureLink ? reply.reply.replace(secureLink, "").trimEnd() : reply.reply;
  const context = state.approvals.find((row) => row.request_id === requestId)?.cancel_requests;
  if (requestId) {
    const approvals = state.approvals.filter((row) => row.request_id !== requestId);
    setPending({ approvals: approval ? [{ ...approval, cancel_requests: context }, ...approvals] : approvals });
  }
  if (isOverCap(reply.reply) && !approval) {
    setPending({
      refusal: {
        requestId: reply.request_id,
        text: reply.reply,
        service: reply.reply.match(/^(.+?) offers \$/i)?.[1],
        context,
      },
    });
  } else if (clearedRefusal && clearedRefusal === state.refusal && /^Set .+ cap to \$/i.test(reply.reply)) {
    setPending({ refusal: null });
  }
  if (approval && reply.reply === approval.summary && !isOverCap(`${approval.scope} ${approval.summary}`)) {
    const { service } = approvalSummary(approval);
    const prompt = approval.scope.startsWith("offer:")
      ? `I found an offer${service ? ` from ${service}` : ""}.`
      : `I’m ready to cancel ${service ?? "this subscription"}.`;
    publishMessage("agent", prompt, requestId ?? undefined);
  } else {
    publishMessage("agent", agentText, requestId ?? undefined, secureLink);
  }
}

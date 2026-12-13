import type { ChatReply, LoginMetadata, RequestView, Subscription, SubscriptionDetails } from "./types";

const BASE = process.env.NEXT_PUBLIC_AGENT_API_URL ?? "http://localhost:8010";
const USER_KEY = "subzero-user-id";
let browserUser: string | undefined;

/** The chat user for this browser. NEXT_PUBLIC_DEMO_USER pins one id (e.g. for a phone pairing);
 * otherwise each browser gets its own random id, kept in localStorage so a reload keeps the same
 * subscriptions. Judges on different browsers never share a ledger or approvals. */
export function userId(): string {
  const pinned = process.env.NEXT_PUBLIC_DEMO_USER;
  if (pinned) return pinned;
  if (browserUser) return browserUser;
  if (typeof window === "undefined") return "demo-user";
  try {
    browserUser = window.localStorage.getItem(USER_KEY) ?? undefined;
    if (!browserUser) {
      browserUser = `web-${crypto.randomUUID()}`;
      window.localStorage.setItem(USER_KEY, browserUser);
    }
  } catch {
    browserUser ??= `web-${crypto.randomUUID()}`; // storage blocked: one id for this tab
  }
  return browserUser;
}

export class AgentApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { ...init, headers: { "content-type": "application/json" } });
  if (!res.ok) throw new AgentApiError((await res.json().catch(() => ({}))).detail ?? `Request failed (${res.status})`, res.status);
  return res.json();
}

export const sendChat = (text: string) =>
  call<ChatReply>("/chat", { method: "POST", body: JSON.stringify({ channel: "web", user_id: userId(), text }) });
export const decide = (approval_id: string, decision: "approved" | "declined") =>
  call<ChatReply>("/approve", { method: "POST", body: JSON.stringify({ approval_id, decision, channel: "web" }) });
export const getLedger = () => call<Subscription[]>(`/ledger?user_id=${encodeURIComponent(userId())}`);
export const getRequest = (id: string) => call<RequestView>(`/requests/${id}`);

export const sendCapChange = (text: string, user = userId()) =>
  call<ChatReply>("/chat", { method: "POST", body: JSON.stringify({ channel: "web", user_id: user, text }) });

const subscriptionPath = (id: string) => `/subscriptions/${encodeURIComponent(id)}`;

export const getSubscription = (id: string) => call<SubscriptionDetails>(subscriptionPath(id), { cache: "no-store" });
export const saveCredentials = (id: string, login: { site_url?: string; username: string; password: string }) =>
  call<LoginMetadata>(`${subscriptionPath(id)}/credentials`, { method: "PUT", body: JSON.stringify(login) });
export async function removeCredentials(id: string) {
  const response = await fetch(`${BASE}${subscriptionPath(id)}/credentials`, { method: "DELETE" });
  if (!response.ok) throw new AgentApiError("Could not remove login", response.status);
}

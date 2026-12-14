import type { ChatReply, LoginMetadata, RequestView, Subscription, SubscriptionDetails } from "./types";

const BASE = process.env.NEXT_PUBLIC_AGENT_API_URL ?? "http://localhost:8010";
const USER_KEY = "subzero-user-id";
const LOGIN_GRANTS_KEY = "subzero-login-grants";
let browserUser: string | undefined;
let grantsRestored = false;
const loginGrants = new Map<string, { token: string; service?: string }>();

function restoreLoginGrants() {
  if (grantsRestored || typeof window === "undefined") return;
  grantsRestored = true;
  try {
    const saved: unknown = JSON.parse(window.sessionStorage.getItem(LOGIN_GRANTS_KEY) ?? "{}");
    if (!saved || typeof saved !== "object" || Array.isArray(saved)) return;
    for (const [id, value] of Object.entries(saved)) {
      if (value && typeof value === "object" && "token" in value && typeof value.token === "string" &&
          "service" in value && typeof value.service === "string") {
        loginGrants.set(id, { token: value.token, service: value.service });
      }
    }
  } catch {
    // Credentials still work from the signed URL if session storage is unavailable.
  }
}

function rememberLoginGrant(id: string, token: string, service: string) {
  loginGrants.set(id, { token, service });
  try {
    window.sessionStorage.setItem(LOGIN_GRANTS_KEY, JSON.stringify(Object.fromEntries(loginGrants)));
  } catch {
    // Keep the grant in memory for this page when session storage is unavailable.
  }
}

function tokenFromLink(id: string): string | undefined {
  if (typeof window === "undefined") return;
  try {
    const pathId = decodeURIComponent(window.location.pathname.split("/").pop() ?? "");
    if (pathId !== id) return;
    return new URLSearchParams(window.location.hash.slice(1)).get("login_token") ?? undefined;
  } catch {
    return;
  }
}

function tokenForSubscription(id: string): string | undefined {
  restoreLoginGrants();
  return tokenFromLink(id) ?? loginGrants.get(id)?.token;
}

export function hasSubscriptionLoginGrant(id: string): boolean {
  return Boolean(tokenForSubscription(id));
}

function tokenForText(text: string): string | undefined {
  restoreLoginGrants();
  const normalized = text.toLocaleLowerCase();
  const matches = [...loginGrants.values()].filter((grant) => grant.service &&
    normalized.includes(grant.service.toLocaleLowerCase()));
  if (!matches.length) return;
  const longest = Math.max(...matches.map((grant) => grant.service?.length ?? 0));
  const specific = matches.filter((grant) => grant.service?.length === longest);
  return specific.length === 1 ? specific[0].token : undefined;
}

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

async function call<T>(path: string, init?: RequestInit, token?: string): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!headers.has("content-type")) headers.set("content-type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(`${BASE}${path}`, { cache: "no-store", ...init, headers });
  if (!res.ok) throw new AgentApiError((await res.json().catch(() => ({}))).detail ?? `Request failed (${res.status})`, res.status);
  return res.json();
}

export const sendChat = (text: string) =>
  call<ChatReply>("/chat", { method: "POST", body: JSON.stringify({ channel: "web", user_id: userId(), text }) }, tokenForText(text));
export const decide = (approval_id: string, decision: "approved" | "declined", subscriptionId?: string) =>
  call<ChatReply>("/approve", { method: "POST", body: JSON.stringify({ approval_id, decision, channel: "web" }) },
    subscriptionId ? tokenForSubscription(subscriptionId) : undefined);
export const getLedger = () => call<Subscription[]>(`/ledger?user_id=${encodeURIComponent(userId())}`);
export const getRequest = (id: string) => call<RequestView>(`/requests/${id}`);

export const sendCapChange = (text: string, user = userId(), subscriptionId?: string) =>
  call<ChatReply>("/chat", { method: "POST", body: JSON.stringify({ channel: "web", user_id: user, text }) },
    subscriptionId ? tokenForSubscription(subscriptionId) : tokenForText(text));

const subscriptionPath = (id: string) => `/subscriptions/${encodeURIComponent(id)}`;

export async function getSubscription(id: string): Promise<SubscriptionDetails> {
  const token = tokenForSubscription(id);
  const details = await call<SubscriptionDetails>(subscriptionPath(id), { cache: "no-store" }, token);
  if (token) rememberLoginGrant(id, token, details.service);
  return details;
}

export const saveCredentials = (id: string, login: { site_url?: string; username: string; password: string }) =>
  call<LoginMetadata>(`${subscriptionPath(id)}/credentials`, { method: "PUT", body: JSON.stringify(login) }, tokenForSubscription(id));
export async function removeCredentials(id: string) {
  const headers = new Headers();
  const token = tokenForSubscription(id);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${BASE}${subscriptionPath(id)}/credentials`, { method: "DELETE", headers });
  if (!response.ok) throw new AgentApiError("Could not remove login", response.status);
}

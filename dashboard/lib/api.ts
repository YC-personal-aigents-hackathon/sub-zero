import type { ChatReply, RequestView, Subscription } from "./types";

const BASE = process.env.NEXT_PUBLIC_AGENT_API_URL ?? "http://localhost:8010";
export const USER_ID = process.env.NEXT_PUBLIC_DEMO_USER ?? "demo-user";

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { ...init, headers: { "content-type": "application/json" } });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? `Request failed (${res.status})`);
  return res.json();
}

export const sendChat = (text: string) =>
  call<ChatReply>("/chat", { method: "POST", body: JSON.stringify({ channel: "web", user_id: USER_ID, text }) });
export const decide = (approval_id: string, decision: "approved" | "declined") =>
  call<ChatReply>("/approve", { method: "POST", body: JSON.stringify({ approval_id, decision, channel: "web" }) });
export const getLedger = () => call<Subscription[]>("/ledger");
export const getRequest = (id: string) => call<RequestView>(`/requests/${id}`);

export const sendCapChange = (text: string, userId = USER_ID) =>
  call<ChatReply>("/chat", { method: "POST", body: JSON.stringify({ channel: "web", user_id: userId, text }) });

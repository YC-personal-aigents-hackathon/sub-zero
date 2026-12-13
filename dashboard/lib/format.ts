import type { EventRow } from "./types";

export function textField(payload: unknown, key: string): string | undefined {
  if (!payload || typeof payload !== "object") return;
  const value = (payload as Record<string, unknown>)[key];
  return typeof value === "string" ? value.trim() || undefined : undefined;
}

export function httpsUrl(value: unknown): string | undefined {
  const url = httpUrl(value);
  return url?.startsWith("https:") ? url : undefined;
}

export function httpUrl(value: unknown): string | undefined {
  if (typeof value !== "string") return;
  try {
    const url = new URL(value);
    if (["http:", "https:"].includes(url.protocol) && !url.username && !url.password) return url.href;
  } catch {
    return;
  }
}

export function outcomeLabel(outcome: unknown): string {
  switch (outcome) {
    case "pass":
    case "verified":
      return "Renewal verified off";
    case "stopped_safely":
      return "Stopped safely";
    case "fail":
      return "Renewal unverified";
    default:
      return "Finished";
  }
}

const actions = new Map([
  ["navigate", ["Open a page", "Opened a page"]],
  ["click", ["Select a control", "Selected a control"]],
  ["fill", ["Fill in a field", "Filled in a field"]],
  ["type", ["Fill in a field", "Filled in a field"]],
  ["confirm_cancel", ["Confirm cancellation", "Sent the cancellation confirmation"]],
  ["offer", ["Review an offer", "Reviewed an offer"]],
  ["accept_offer", ["Accept an offer", "Accepted an offer"]],
  ["upgrade", ["Review an upgrade", "Selected an upgrade"]],
  ["pay", ["Make a payment", "Submitted a payment"]],
]);

export function stepLabel(payload: unknown): string {
  if (payload && typeof payload === "object") {
    if ("page_changed_in" in payload) return "The site changed while waiting for approval";
    if ("playbook" in payload) return "Rechecked the site before continuing";
  }
  const message = textField(payload, "message") ?? textField(payload, "description");
  if (message) return message;

  const executed = textField(payload, "executed");
  if (executed) return actions.get(executed)?.[1] ?? "Completed a site action";

  const action = payload && typeof payload === "object" && "action" in payload
    ? payload.action
    : undefined;
  const kind = textField(action, "kind") ?? textField(payload, "kind");
  const label = kind && actions.get(kind)?.[0];
  return label ? `Checked whether to ${label.toLowerCase()}` : "Checked the subscription site";
}

export function eventLabel(event: EventRow): string {
  switch (event.type) {
    case "step":
      return stepLabel(event.payload);
    case "block":
      return "Refused";
    case "approval_requested":
      return "Waiting for your OK";
    case "viewer_url":
      return httpsUrl(textField(event.payload, "url")) ? "Opened the live browser" : "Live browser";
    case "done":
      return outcomeLabel(textField(event.payload, "outcome"));
    default:
      return event.type.replace(/[_-]+/g, " ").replace(/^./, (letter) => letter.toUpperCase());
  }
}

export function mergeRecentEvents(previous: EventRow[], incoming: EventRow[], limit?: number): EventRow[] {
  const byId = new Map(previous.map((event) => [event.id, event]));
  for (const event of incoming) byId.set(event.id, event);
  return [...byId.values()]
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) || b.id - a.id)
    .slice(0, limit);
}

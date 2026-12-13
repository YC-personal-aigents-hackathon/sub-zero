import { eventLabel, httpsUrl, textField } from "./format";
import type { CancelRun, EventRow, Subscription } from "./types";

export const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  trailingZeroDisplay: "stripIfInteger",
});

export const dateTime = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

export type ActivityRun = {
  request: CancelRun;
  subscription: Subscription;
  events: EventRow[];
  updatedAt: string;
  stepCount: number;
  viewer?: string;
};

export function groupRuns(subscriptions: Subscription[], requests: CancelRun[], events: EventRow[]) {
  const grouped = new Map<string, EventRow[]>();
  for (const event of events) {
    if (!event.request_id) continue;
    const group = grouped.get(event.request_id) ?? [];
    group.push(event);
    grouped.set(event.request_id, group);
  }

  const bySubscription = new Map(subscriptions.map((subscription) => [subscription.id, subscription]));
  return requests.flatMap((request): ActivityRun[] => {
    const subscription = bySubscription.get(request.subscription_id);
    if (!subscription) return [];
    const history = (subscription.history ?? []).filter((step) => step.request_id === request.id);
    const timeline = grouped.get(request.id) ?? [];
    const done = timeline.find((event) => event.type === "done");
    const outcome = done && textField(done.payload, "outcome");
    const latestApproval = timeline.findIndex((event) => event.type === "approval_requested");
    const viewer = timeline.find((event, index) =>
      event.type === "viewer_url" && (latestApproval < 0 || index < latestApproval));
    const seenSteps = new Set(timeline.map((event) => event.payload.step_no));
    const steps = history.filter((step) => !seenSteps.has(step.step_no)).map((step): EventRow => ({
      id: -step.id,
      request_id: request.id,
      type: step.policy_result === "block" ? "block" : "step",
      payload: step,
      created_at: step.created_at,
    }));
    const allEvents = [...timeline, ...steps].sort(
      (a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) || b.id - a.id,
    );
    const updatedAt = [allEvents[0]?.created_at, request.ended_at, request.started_at]
      .reduce<string>((latest, date) => date && Date.parse(date) > Date.parse(latest) ? date : latest, request.started_at);

    return [{
      request: done ? {
        ...request,
        state: "done",
        outcome: outcome === "pass" || outcome === "fail" || outcome === "stopped_safely" ? outcome : request.outcome,
      } : request,
      subscription,
      events: allEvents,
      updatedAt,
      stepCount: Math.max(
        new Set(allEvents.map((event) => event.payload.step_no).filter(Number.isInteger)).size,
        timeline.filter((event) => event.type === "step" && event.payload.executed).length,
      ),
      viewer: viewer && httpsUrl(viewer.payload.url),
    }];
  }).sort((a, b) => Date.parse(b.updatedAt) - Date.parse(a.updatedAt));
}

export function runOutcome(run: ActivityRun) {
  switch (run.request.state) {
    case "awaiting_approval": return "Waiting for your OK";
    case "verifying": return "Verifying renewal";
    case "running": return "In progress";
    case "done":
      switch (run.request.outcome) {
        case "pass": return "Verified";
        case "stopped_safely": return "Stopped safely";
        case "fail": return "Renewal unverified";
        default: return "Finished";
      }
  }
}

export function capEventLabel(event: EventRow) {
  const value = event.payload.cap;
  return value !== null && value !== undefined && Number.isFinite(Number(value))
    ? `Cap changed to ${money.format(Number(value))}`
    : "Spending cap changed";
}

export function visibleStep(event: EventRow) {
  // Policy checks have their own records. Ordinary allowed checks duplicate the execution.
  return event.type !== "step" || event.payload.policy_result !== "allow" || event.id < 0;
}

export function currentStep(run: ActivityRun) {
  if (run.request.state === "done") return runOutcome(run);
  if (run.request.state === "awaiting_approval") return "Paused for your approval.";
  if (run.request.state === "verifying") return "Checking that renewal is off.";
  const event = run.events.find((event) => event.type === "step" && visibleStep(event));
  return event ? eventLabel(event) : "Opening the subscription site.";
}

export function blockReason(event: EventRow) {
  const rule = textField(event.payload, "rule_id") ?? textField(event.payload, "rule");
  const reason = textField(event.payload, "reason") ?? textField(event.payload, "message");
  return { rule, reason: reason ?? "The action was refused by policy." };
}

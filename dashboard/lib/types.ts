export type SubStatus = "active" | "cancel-pending" | "cancelled";
export type Subscription = { id: string; service: string; monthly_price: number; cap: number; status: SubStatus; history?: ActionLogRow[] };
export type ActionLogRow = { id: number; request_id: string; step_no: number; action: { kind: string; instruction?: string; amount?: string }; policy_result: "allow" | "block" | "needs_approval"; rule_id: string | null; reason: string | null; created_at: string };
export type Approval = { id: string; request_id: string; scope: string; summary: string; screenshot_ref: string | null; status: "pending" | "approved" | "declined"; channel: string; requested_at: string; decided_at: string | null };
export type ChatReply = { reply: string; request_id: string | null; pending_approval: Approval | null };
export type RequestView = { state: string; outcome: "pass" | "fail" | "stopped_safely" | null; receipt: Record<string, unknown> | null; trace_url: string | null; recording_url: string | null };
export type EventRow = { id: number; request_id: string | null; type: "step" | "block" | "approval_requested" | "viewer_url" | "done" | string; payload: Record<string, unknown>; created_at: string };

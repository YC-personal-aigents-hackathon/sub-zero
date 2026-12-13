import { blockReason, dateTime, visibleStep } from "@/lib/activity";
import { eventLabel } from "@/lib/format";
import type { EventRow } from "@/lib/types";

export function PolicyBlock({ event }: { event: EventRow }) {
  const { rule, reason } = blockReason(event);
  return <span className="policy-block"><strong>{rule ? `Rule ${rule}` : "Refused by policy"}</strong><span>{reason}</span></span>;
}

export default function Timeline({
  events, oldestFirst = false, includeBlocks = true,
}: {
  events: EventRow[];
  oldestFirst?: boolean;
  includeBlocks?: boolean;
}) {
  const ordered = events.filter((event) => visibleStep(event) && (includeBlocks || event.type !== "block"));
  if (oldestFirst) ordered.reverse();

  if (!ordered.length) return <p className="empty-inline">No steps recorded yet.</p>;
  return (
    <ol className="timeline">
      {ordered.map((event) => (
        <li key={event.id} data-tone={event.type === "approval_requested" ? "waiting" : undefined}>
          {event.type === "block" ? <PolicyBlock event={event} /> : <span>{eventLabel(event)}</span>}
          <time dateTime={event.created_at}>{dateTime.format(new Date(event.created_at))}</time>
        </li>
      ))}
    </ol>
  );
}

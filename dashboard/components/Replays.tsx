import { dateTime, runOutcome, type ActivityRun } from "@/lib/activity";
import { httpsUrl } from "@/lib/format";
import { Icon } from "./Icons";

export function RunLinks({ recording, trace }: { recording?: string | null; trace?: string | null }) {
  const recordingUrl = httpsUrl(recording);
  const traceUrl = httpsUrl(trace);
  if (!recordingUrl && !traceUrl) return null;
  return (
    <div className="run-links">
      {recordingUrl && <a href={recordingUrl} target="_blank" rel="noreferrer">View recording <Icon name="arrow" /></a>}
      {traceUrl && <a href={traceUrl} target="_blank" rel="noreferrer">Open trace <Icon name="arrow" /></a>}
    </div>
  );
}

export function Receipt({ service }: { service?: string }) {
  return (
    <div className="receipt">
      <Icon name="check" />
      <div>
        <strong>Renewal is off</strong>
        <p>{service ? `${service} cancellation verified.` : "Cancellation verified."}</p>
      </div>
    </div>
  );
}

export default function Replays({ runs }: { runs: ActivityRun[] }) {
  if (!runs.length) return <p className="empty-inline">No finished runs yet.</p>;
  return (
    <ul className="past-runs">
      {runs.map((run) => (
        <li key={run.request.id}>
          <time dateTime={run.updatedAt}>{dateTime.format(new Date(run.updatedAt))}</time>
          {run.request.outcome === "pass" ? <Receipt /> : <strong>{runOutcome(run)}</strong>}
          <RunLinks recording={run.request.recording_url} trace={run.request.trace_url} />
        </li>
      ))}
    </ul>
  );
}

"use client";

import { useEffect, useRef, useState } from "react";
import { currentStep, type ActivityRun } from "@/lib/activity";
import { Icon } from "./Icons";
import { RunLinks } from "./Replays";
import Timeline from "./Timeline";

function Viewer({ src }: { src: string }) {
  const [loaded, setLoaded] = useState(false);
  return (
    <div className="viewer" data-loaded={loaded}>
      {!loaded && <p role="status">Connecting to the live browser…</p>}
      <iframe src={src} title="Live view of the agent’s browser" referrerPolicy="no-referrer" onLoad={() => setLoaded(true)} />
    </div>
  );
}

export default function LiveView({ run, onClose }: { run: ActivityRun; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const active = run.request.state === "running" || run.request.state === "verifying";
  const src = active ? run.viewer : undefined;

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  return (
    <dialog ref={dialog} className="live-drawer" aria-labelledby="live-title" onClose={onClose}>
      <div className="drawer-header">
        <div>
          <h2 id="live-title">{run.request.state === "done" ? "Run finished" : "Live session"}</h2>
          <p>Cancel {run.subscription.service}</p>
        </div>
        <button className="icon-button" type="button" aria-label="Close live session" onClick={() => dialog.current?.close()}>
          <Icon name="close" size={20} />
        </button>
      </div>
      <div className="drawer-content">
        {src ? <Viewer key={src} src={src} /> : (
          <div className="viewer">
            <Icon name="screen" size={26} />
            <p role="status">
              {active ? "Waiting for the live browser to connect."
                : run.request.state === "done" ? "The browser session has ended." : "The browser is paused for approval."}
            </p>
          </div>
        )}
        <div className="viewer-caption">
          <p aria-live="polite">{currentStep(run)}</p>
          {src && <a href={src} target="_blank" rel="noreferrer">Open viewer in a new tab <Icon name="arrow" /></a>}
          <RunLinks recording={run.request.recording_url} trace={run.request.trace_url} />
        </div>
        <h3 className="drawer-steps-heading">Steps so far</h3>
        <Timeline events={run.events} oldestFirst />
      </div>
    </dialog>
  );
}

"use client";

import { useState } from "react";
import { sendChat } from "@/lib/api";
import type { Subscription } from "@/lib/types";

/** Changes the cap only by sending the user's own explicit command to the agent ("Set my X cap to $N").
 *  The agent applies and logs it; the model can never change a cap. */
export default function SpendingCapControl({ subscription, onChange }: { subscription: Subscription; onChange: () => void }) {
  const [value, setValue] = useState(String(subscription.cap));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const amount = Number(value);
  const valid = value.trim() !== "" && Number.isFinite(amount) && amount >= 0 && amount !== subscription.cap;

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!valid || busy) return;
    setBusy(true);
    setMessage("");
    try {
      const reply = await sendChat(`Set my ${subscription.service} cap to $${amount}`);
      setMessage(reply.reply);
      onChange();
    } catch {
      setMessage("Couldn’t reach the agent. Check that it is running, then try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="cap-control" onSubmit={save} aria-label={`Spending cap for ${subscription.service}`}>
      <label htmlFor="cap-input">Spending cap (dollars a month)</label>
      <div className="cap-control-row">
        <input id="cap-input" type="number" inputMode="decimal" min="0" step="1" value={value}
          onChange={(e) => setValue(e.target.value)} disabled={busy} />
        <button className="button-secondary" type="submit" disabled={!valid || busy}>{busy ? "Saving…" : "Update cap"}</button>
      </div>
      <p className="cap-control-note">The cap is a hard limit. The agent refuses any offer above it, even if you say yes.</p>
      {message && <p role="status">{message}</p>}
    </form>
  );
}

"use client";

import { useEffect, useState, type FormEvent } from "react";
import { dateTime, money } from "@/lib/activity";
import { AgentApiError, getSubscription, removeCredentials, saveCredentials } from "@/lib/api";
import { httpUrl } from "@/lib/format";
import type { Subscription, SubscriptionDetails } from "@/lib/types";
import { Icon } from "./Icons";

export default function SubscriptionLogin({
  subscription, initialDetails, onChange,
}: {
  subscription: Subscription;
  initialDetails?: SubscriptionDetails;
  onChange: () => void;
}) {
  const { id } = subscription;
  const [details, setDetails] = useState(initialDetails);
  const [loadError, setLoadError] = useState<"unavailable" | "retry" | "secure">();
  const [revision, setRevision] = useState(0);
  const [editing, setEditing] = useState(false);
  const [site, setSite] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ text: string; error?: boolean }>();

  useEffect(() => {
    if (initialDetails && revision === 0) return;
    let active = true;
    void getSubscription(id).then((result) => {
      if (!active) return;
      setDetails(result);
      setLoadError(undefined);
    }, (error) => {
      if (!active) return;
      setLoadError(error instanceof AgentApiError && error.status === 404 ? "unavailable" :
        error instanceof AgentApiError && error.status === 403 ? "secure" : "retry");
    });
    return () => { active = false; };
  }, [id, initialDetails, revision]);

  const service = details?.service ?? subscription.service;
  const saved = details ? details.has_credentials : subscription.has_credentials;
  const savedUsername = details ? details.login_username : subscription.login_username;
  const savedAt = details?.credentials_updated_at;
  const siteUrl = httpUrl(details ? details.site_url : subscription.site_url);

  function edit() {
    setSite(siteUrl ?? "");
    setUsername(savedUsername ?? "");
    setFeedback(undefined);
    setEditing(true);
  }

  function clearEditor() {
    setPassword("");
    setShowPassword(false);
    setEditing(false);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!details || !username.trim() || !password || busy) return;
    const enteredSite = site.trim();
    const cleanSite = enteredSite ? httpUrl(enteredSite) : undefined;
    if (enteredSite && !cleanSite) {
      setFeedback({ text: "Enter an HTTP or HTTPS site URL without sign-in details.", error: true });
      return;
    }
    setBusy(true);
    setFeedback(undefined);
    try {
      const metadata = await saveCredentials(id, { site_url: cleanSite, username: username.trim(), password });
      setDetails({ ...details, ...metadata, site_url: cleanSite ?? details.site_url });
      clearEditor();
      setFeedback({ text: "Login saved." });
      onChange();
    } catch {
      setFeedback({ text: "Couldn’t save the login. Check your connection and try again.", error: true });
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!saved || busy) return;
    setBusy(true);
    setFeedback(undefined);
    try {
      await removeCredentials(id);
      setDetails((previous) => previous && {
        ...previous, has_credentials: false, login_username: null, credentials_updated_at: null,
      });
      clearEditor();
      setFeedback({ text: "Login removed." });
      onChange();
    } catch {
      setFeedback({ text: "Couldn’t remove the login. Try again.", error: true });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="detail-access" id="subscription-login" aria-labelledby="login-heading">
      <h2 id="login-heading">Details and login</h2>
      <div className="login-section">
        <dl className="login-facts">
          <div><dt>Service</dt><dd>{service}</dd></div>
          <div><dt>Monthly price</dt><dd>{money.format(subscription.monthly_price)}</dd></div>
          <div><dt>Spending cap</dt><dd>{money.format(subscription.cap)}</dd></div>
          <div><dt>Site</dt><dd>{siteUrl ? <a href={siteUrl} target="_blank" rel="noreferrer">{siteUrl} <Icon name="arrow" /></a> : "No site added"}</dd></div>
          <div><dt>Saved username</dt><dd>{savedUsername || "—"}</dd></div>
          <div>
            <dt>Login</dt>
            <dd>{saved ? savedAt && Number.isFinite(Date.parse(savedAt))
              ? <>Login saved on <time dateTime={savedAt}>{dateTime.format(new Date(savedAt))}</time></>
              : "Login saved" : "No login saved yet"}</dd>
          </div>
        </dl>
        {loadError && !details && (
          <div className="login-actions">
            <p role="status">{loadError === "unavailable" ? "Login setup is unavailable on this server." :
              loadError === "secure" ? "Open the secure subscription link from chat to manage this login." :
                "Couldn’t load login settings."}</p>
            <button className="button-secondary" type="button" onClick={() => setRevision((current) => current + 1)}>Try again</button>
          </div>
        )}
        {!details && !loadError && <p className="empty-inline" role="status">Loading login settings…</p>}
        {details && !editing && (
          <div className="login-actions">
            <button className="button" type="button" onClick={edit} disabled={busy}>{saved ? "Update login" : "Add login"}</button>
            {saved && <button className="button-secondary" type="button" onClick={() => void remove()} disabled={busy}>{busy ? "Removing…" : "Remove login"}</button>}
          </div>
        )}
        {details && editing && (
          <form className="login-form" onSubmit={save}>
            <label>Site URL
              <input className="input" type="url" autoComplete="url" placeholder="https://example.com" value={site} onChange={(event) => setSite(event.target.value)} disabled={busy} />
            </label>
            <label>Username
              <input className="input" type="text" autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required disabled={busy} />
            </label>
            <div className="login-password">
              <label htmlFor="subscription-password">Password</label>
              <div>
                <input
                  className="input" id="subscription-password" type={showPassword ? "text" : "password"}
                  autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)}
                  placeholder={saved ? "Saved" : undefined} required disabled={busy}
                />
                <button className="button-secondary" type="button" onClick={() => setShowPassword((visible) => !visible)} disabled={busy}>
                  {showPassword ? "Hide" : "Show"}<span className="sr-only"> password</span>
                </button>
              </div>
            </div>
            <div className="login-actions">
              <button className="button" type="submit" disabled={busy || !username.trim() || !password}>
                {busy ? "Saving…" : saved ? "Update login" : "Save login"}
              </button>
              <button className="button-secondary" type="button" onClick={clearEditor} disabled={busy}>Close</button>
            </div>
          </form>
        )}
        {feedback && <p className="login-feedback" role={feedback.error ? "alert" : "status"}>{feedback.text}</p>}
      </div>
    </section>
  );
}

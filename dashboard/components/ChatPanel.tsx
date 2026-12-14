"use client";

import Link from "next/link";
import {
  useEffect, useRef, useState, useSyncExternalStore, type FormEvent, type KeyboardEvent,
} from "react";
import { currentStep, type ActivityRun } from "@/lib/activity";
import { getRequest, sendChat } from "@/lib/api";
import { httpsUrl, textField } from "@/lib/format";
import {
  getPending, isOverCap, publishMessage, publishReply, setPending, subscribeMessages, usePending,
  type Message,
} from "@/lib/pending";
import type { RequestView } from "@/lib/types";
import ApprovalCard from "./ApprovalCard";
import { useDashboard } from "./DashboardProvider";
import { Icon } from "./Icons";
import LiveView from "./LiveView";
import { Receipt, RunLinks } from "./Replays";
import { PolicyBlock } from "./Timeline";

const storageKey = "subzero-chat-v1";
const suggestions = [
  { label: "Cancel IronGym", text: "Cancel IronGym" },
  { label: "Status", text: "What is my status?" },
];
const mobileQuery = "(max-width: 560px)";

function subscribeMobile(callback: () => void) {
  const query = window.matchMedia(mobileQuery);
  query.addEventListener("change", callback);
  return () => query.removeEventListener("change", callback);
}

function loadMessages(): Message[] {
  try {
    const stored: unknown = JSON.parse(sessionStorage.getItem(storageKey) ?? "[]");
    if (Array.isArray(stored)) {
      return stored.filter((message): message is Message =>
        message && (message.role === "agent" || message.role === "user") && typeof message.text === "string")
        .map((message) => ({ ...message, secureLink: undefined,
          text: message.text.replace(/https?:\/\/[^\s]+\/subscriptions\/[A-Za-z0-9_-]+#login_token=[A-Za-z0-9_-]+/g, "secure login link") }));
    }
  } catch {
    // Chat also works when browser storage is unavailable.
  }
  return [];
}

function AgentMessage({ text, secureLink }: { text: string; secureLink?: string }) {
  const links = /\[([^\]\n]+)\]\((\/subscriptions\/[A-Za-z0-9_-]+)\)|(\/subscriptions\/[A-Za-z0-9_-]+)/g;
  const parts = [];
  let start = 0;
  for (const link of text.matchAll(links)) {
    const index = link.index;
    // Only turn same-origin paths into links.
    if (!link[2] && index > 0 && /[a-z0-9/:]/i.test(text[index - 1])) continue;
    parts.push(text.slice(start, index));
    parts.push(<Link href={link[2] ?? link[3]} key={index}>{link[1] ?? "Open subscription"}</Link>);
    start = index + link[0].length;
  }
  parts.push(text.slice(start));
  if (secureLink) parts.push(" ", <a href={secureLink} key="secure-login-link">Open secure login form</a>);
  return parts;
}

function ChatRun({
  run, details, openLive,
}: {
  run?: ActivityRun;
  details?: RequestView;
  openLive: (id: string) => void;
}) {
  if (!run && details?.state !== "done") return null;
  const state = run?.request.state === "done" || details?.state === "done" ? "done" : run?.request.state;
  const verified = state === "done" && (run?.request.outcome === "pass" || details?.outcome === "pass");
  const active = state === "running" || state === "verifying";
  const recording = httpsUrl(run?.request.recording_url) ?? details?.recording_url;
  const trace = httpsUrl(run?.request.trace_url) ?? details?.trace_url;
  const overCap = state !== "done" && run?.events.find((event) => event.type === "block" &&
    event.payload.rule_id === "P1" && isOverCap(textField(event.payload, "reason") ?? "") &&
    ["offer", "accept", "accept_offer", "upgrade"].includes(textField(event.payload.action, "kind") ?? ""));

  return (
    <>
      {overCap && <div className="chat-refusal">
        <PolicyBlock event={overCap} />
        <p>The spending cap is a hard limit. To raise it, send “Set my {run?.subscription.service} cap to [amount]”.</p>
      </div>}
      <div className="chat-run">
        <span className="chat-run-icon"><Icon name="screen" size={19} /></span>
        <div className="chat-run-body">
          <div className="chat-run-heading">
            <strong>{state === "done" ? "Run finished" : active ? "Live session" : "Session paused"}</strong>
            {active && <span className="live-tag">Live</span>}
          </div>
          {run && <p>{state === "done" ? run.subscription.service : currentStep(run)}</p>}
          {active && run && <button className="text-action" type="button" onClick={() => openLive(run.request.id)}>View live <Icon name="arrow" /></button>}
          {state === "done" && <RunLinks recording={recording} trace={trace} />}
        </div>
      </div>
      {verified && <Receipt service={run?.subscription.service ?? textField(details?.receipt, "service")} />}
    </>
  );
}

export default function ChatPanel() {
  const dashboard = useDashboard();
  const { approvals, refusal, refresh, chatOpen, setChatOpen, runs } = dashboard;
  const { progress } = usePending();
  const [messages, setMessages] = useState<Message[]>([]);
  const [details, setDetails] = useState<Record<string, RequestView>>({});
  const [observedRuns, setObservedRuns] = useState<Set<string>>(() => new Set());
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [drawerId, setDrawerId] = useState<string>();
  const mobile = useSyncExternalStore(subscribeMobile, () => window.matchMedia(mobileQuery).matches, () => false);
  const conversation = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLElement>(null);
  const follow = useRef(true);
  const drawer = runs.find((run) => run.request.id === drawerId);

  useEffect(() => {
    let history = loadMessages();
    let mounted = true;
    const reads = new Map<string, number>();
    function readRequest(id: string) {
      const revision = (reads.get(id) ?? 0) + 1;
      reads.set(id, revision);
      void getRequest(id).then((view) => {
        if (mounted && reads.get(id) === revision) setDetails((previous) => ({ ...previous, [id]: view }));
      }).catch(() => { /* Realtime and the ledger still supply the run status. */ });
    }
    const unsubscribe = subscribeMessages((message) => {
      history = [...history, message];
      setMessages(history);
      if (message.requestId) readRequest(message.requestId);
      try {
        sessionStorage.setItem(storageKey, JSON.stringify(history.map(({ role, text, requestId }) => ({ role, text, requestId }))));
      } catch {
        // Keep the conversation available in memory.
      }
    });
    queueMicrotask(() => {
      if (mounted) setMessages(history);
    });
    return () => {
      mounted = false;
      unsubscribe();
    };
  }, []);

  useEffect(() => {
    const activeIds = runs.filter((run) => run.request.state !== "done").map((run) => run.request.id);
    if (!activeIds.length) return;
    queueMicrotask(() => setObservedRuns((previous) => activeIds.every((id) => previous.has(id))
      ? previous : new Set([...previous, ...activeIds])));
  }, [runs]);

  useEffect(() => {
    if (chatOpen) {
      follow.current = true;
      if (mobile) closeButton.current?.focus();
      else (input.current?.disabled ? closeButton.current : input.current)?.focus();
    }
  }, [chatOpen, mobile]);

  useEffect(() => {
    const log = conversation.current;
    if (chatOpen && log && follow.current) log.scrollTop = log.scrollHeight;
  }, [chatOpen, messages, runs, approvals, refusal, details, progress]);

  useEffect(() => {
    if (!chatOpen || drawer) return;
    function onKey(event: globalThis.KeyboardEvent) {
      if (event.key === "Escape" && !event.defaultPrevented) {
        event.preventDefault();
        setChatOpen(false);
        requestAnimationFrame(() => launcher.current?.focus());
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [chatOpen, drawer, setChatOpen]);

  function closeChat() {
    setChatOpen(false);
    requestAnimationFrame(() => launcher.current?.focus());
  }

  function trapFocus(event: KeyboardEvent<HTMLElement>) {
    if (!mobile || event.key !== "Tab") return;
    const elements = panel.current?.querySelectorAll<HTMLElement>(
      "a[href], button:not(:disabled), input:not(:disabled), [tabindex='0']",
    );
    if (!elements?.length) return;
    const first = elements[0];
    const last = elements[elements.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  async function send(text: string) {
    const message = text.trim();
    if (!message || getPending().progress) return;
    follow.current = true;
    setPending({ progress: /^cancel\b/i.test(message) ? "Opening the site and checking your account." : "Working on your request." });
    setError("");
    publishMessage("user", message);
    try {
      publishReply(await sendChat(message));
      if (text === draft) setDraft("");
    } catch (failure) {
      setError(failure instanceof Error && failure.message === "Unknown subscription"
        ? "I couldn’t find that subscription. Check the name and try again."
        : "Couldn’t send your message. Check your connection and try again.");
    } finally {
      setPending({ progress: null });
      refresh();
      window.setTimeout(refresh, 1500); // catch writes that land just after the reply (new subscription, caps, events)
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send(draft);
  }

  const lastMessageByRun = new Map(messages.flatMap((message, index) =>
    message.requestId ? [[message.requestId, index] as const] : []));
  const renderRun = (runId: string) => {
    const run = runs.find((row) => row.request.id === runId);
    const runApprovals = approvals.filter((approval) => approval.request_id === runId);
    const runRefusal = refusal?.requestId === runId ? refusal : null;
    const approvalExplainsPause = run?.request.state === "awaiting_approval" && (runApprovals.length || runRefusal);
    return (
      <>
        {!approvalExplainsPause && <ChatRun run={run} details={details[runId]} openLive={setDrawerId} />}
        {runApprovals.map((approval) => (
          <ApprovalCard key={approval.id} approval={approval} subscription={dashboard.approvalSubscription(approval)} onChange={refresh} />
        ))}
        {runRefusal && <ApprovalCard key={runRefusal.text} subscription={dashboard.approvalSubscription()} onChange={refresh} />}
      </>
    );
  };

  const additionalRuns = new Set([
    ...runs
      .filter((run, index) => index === 0 || run.request.state !== "done" || observedRuns.has(run.request.id))
      .map((run) => run.request.id),
    ...approvals.map((approval) => approval.request_id),
    ...(refusal?.requestId ? [refusal.requestId] : []),
  ].filter((id) => !lastMessageByRun.has(id)));

  return (
    <>
      <button
        className="chat-launcher" type="button" ref={launcher} hidden={chatOpen}
        onClick={() => setChatOpen(true)} aria-label="Open chat" aria-controls="chat-panel" aria-expanded={chatOpen}
        aria-describedby={approvals.length ? "chat-pending-count" : undefined}
      >
        <Icon name="chat" size={24} />
        {!!approvals.length && <>
          <span className="chat-notification" aria-hidden="true">{approvals.length}</span>
          <span className="sr-only" id="chat-pending-count">{approvals.length} pending {approvals.length === 1 ? "approval" : "approvals"}</span>
        </>}
      </button>
      <section
        className="chat-panel" id="chat-panel" ref={panel} hidden={!chatOpen} onKeyDown={trapFocus}
        aria-labelledby="chat-heading" role={mobile ? "dialog" : undefined} aria-modal={mobile || undefined}
      >
        <header className="chat-header">
          <div><Icon name="chat" size={19} /><h2 id="chat-heading">Subzero chat</h2></div>
          <button className="icon-button" type="button" aria-label="Close chat" ref={closeButton} onClick={closeChat}>
            <Icon name="close" size={20} />
          </button>
        </header>
        <div
          className="chat-log" ref={conversation} role="log" aria-label="Conversation" tabIndex={0}
          onScroll={(event) => {
            const log = event.currentTarget;
            follow.current = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
          }}
        >
          {!messages.length && !additionalRuns.size && !refusal && (
            <div className="empty-chat">
              <h3>How can I help?</h3>
              <p>Track a subscription, check its status, or ask me to cancel it.</p>
            </div>
          )}
          {messages.map((message, index) => (
            <div className="chat-turn" key={index}>
              <div className="chat-message" data-role={message.role}>
                <span>{message.role === "user" ? "You" : "Subzero"}</span>
                <p>{message.role === "agent" ? <AgentMessage text={message.text} secureLink={message.secureLink} /> : message.text}</p>
              </div>
              {message.requestId && lastMessageByRun.get(message.requestId) === index && renderRun(message.requestId)}
            </div>
          ))}
          {[...additionalRuns].map((runId) => <div className="chat-turn" key={runId}>{renderRun(runId)}</div>)}
          {refusal && !refusal.requestId && <ApprovalCard key={refusal.text} subscription={dashboard.approvalSubscription()} onChange={refresh} />}
          {progress && <p className="chat-progress" role="status">{progress}</p>}
        </div>
        <div className="chat-controls">
          {error && <p className="chat-error" role="alert">{error}</p>}
          <div className="chat-suggestions" aria-label="Quick starts">
            {suggestions.map(({ label, text }) => (
              <button className="button-secondary" key={label} type="button" disabled={!!progress} onClick={() => void send(text)}>{label}</button>
            ))}
          </div>
          <form className="chat-composer" onSubmit={submit}>
            <label className="sr-only" htmlFor="chat-message">Message Subzero</label>
            <input className="input" id="chat-message" ref={input} placeholder="Message Subzero" value={draft}
              onChange={(event) => setDraft(event.target.value)} disabled={!!progress} />
            <button className="button" type="submit" disabled={!!progress || !draft.trim()}>Send</button>
          </form>
        </div>
      </section>
      {drawer && <LiveView run={drawer} onClose={() => {
        setDrawerId(undefined);
        requestAnimationFrame(() => {
          if (!panel.current?.contains(document.activeElement)) closeButton.current?.focus();
        });
      }} />}
    </>
  );
}

"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { sendChat } from "@/lib/api";
import {
  getPending, publishMessage, publishReply, setPending, subscribeMessages, usePending,
  type Message,
} from "@/lib/pending";

const storageKey = "subzero-chat-v1";
const suggestions = ["Cancel IronGym", "What is my status?"];

function loadMessages(): Message[] {
  try {
    const stored: unknown = JSON.parse(sessionStorage.getItem(storageKey) ?? "[]");
    if (Array.isArray(stored)) {
      return stored.filter((message): message is Message =>
        message && (message.role === "agent" || message.role === "user") && typeof message.text === "string");
    }
  } catch {
    // Chat still works when browser storage is unavailable.
  }
  return [];
}

export default function ChatPanel() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const { progress } = usePending();
  const conversation = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let history = loadMessages();
    const unsubscribe = subscribeMessages((message) => {
      history = [...history, message];
      setMessages(history);
      try {
        sessionStorage.setItem(storageKey, JSON.stringify(history));
      } catch {
        // Keep the conversation available in memory.
      }
    });
    let mounted = true;
    queueMicrotask(() => {
      if (mounted) setMessages(history);
    });
    return () => {
      mounted = false;
      unsubscribe();
    };
  }, []);

  useEffect(() => {
    const log = conversation.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [messages]);

  async function send(text: string) {
    if (!text.trim() || getPending().progress) return;
    const message = text.trim();
    setPending({
      progress: /^cancel\b/i.test(message)
        ? "Opening the site and checking your account."
        : "Working on your request.",
    });
    setError("");
    publishMessage("user", message);
    try {
      publishReply(await sendChat(message));
      if (text === draft) setDraft("");
    } catch (failure) {
      setError(failure instanceof Error && failure.message === "Unknown subscription"
        ? "I couldn't find that subscription. Check its name in your ledger and try again."
        : "Couldn't send your message. Check your connection and try again.");
    } finally {
      setPending({ progress: null });
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send(draft);
  }

  return (
    <section className="panel subzero-chat" aria-labelledby="subzero-chat-heading">
      <h2 id="subzero-chat-heading">Chat</h2>
      <div className="subzero-chat-log" ref={conversation} role="log" aria-label="Conversation" tabIndex={messages.length ? 0 : undefined}>
        {messages.length ? (
          <ol>
            {messages.map((message, index) => (
              <li className={message.role === "user" ? "subzero-chat-user" : undefined} key={index}>
                <span>{message.role === "user" ? "You" : "Subzero"}</span>
                <p>{message.text}</p>
              </li>
            ))}
          </ol>
        ) : (
          <p className="muted">Tell Subzero what you’d like to cancel or ask for an update.</p>
        )}
      </div>
      <p className="subzero-chat-progress" role="status">{progress}</p>
      {error && <p className="subzero-chat-error" role="alert">{error}</p>}
      <div className="subzero-chat-suggestions">
        {suggestions.map((text) => (
          <button key={text} type="button" disabled={!!progress} onClick={() => void send(text)}>{text}</button>
        ))}
      </div>
      <form onSubmit={submit}>
        <label htmlFor="subzero-chat-message">Message</label>
        <div className="subzero-chat-composer">
          <input
            id="subzero-chat-message"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            disabled={!!progress}
          />
          <button type="submit" disabled={!!progress || !draft.trim()}>Send</button>
        </div>
      </form>
      <style>{`
        .subzero-chat { min-width: 0; }
        .subzero-chat-log {
          margin: 12px 0 0;
          min-height: 112px;
          max-height: 340px;
          overflow: auto;
          overflow-wrap: anywhere;
        }
        .subzero-chat-log ol { display: grid; gap: 14px; list-style: none; margin: 0; padding: 0; }
        .subzero-chat-log li { max-width: 90%; }
        .subzero-chat-log li span { display: block; font-size: 13px; color: var(--muted); }
        .subzero-chat-log p { white-space: pre-wrap; }
        .subzero-chat-log .subzero-chat-user {
          justify-self: end;
          text-align: right;
          font-weight: 600;
          border-right: 2px solid var(--line);
          padding-right: 10px;
        }
        .subzero-chat-progress:not(:empty), .subzero-chat-error { margin-top: 12px; }
        .subzero-chat-progress { color: var(--muted); font-size: 14px; }
        .subzero-chat-error { color: var(--ink); font-weight: 600; }
        .subzero-chat-suggestions {
          display: flex;
          flex-wrap: wrap;
          gap: 0 16px;
          border-top: 1px solid var(--line);
          padding-top: 6px;
          margin-top: 14px;
        }
        .subzero-chat-suggestions button {
          background: transparent;
          border: 0;
          color: var(--accent);
          min-height: 40px;
          padding: 0;
          text-decoration: underline;
          text-underline-offset: 3px;
        }
        .subzero-chat form label { display: block; font-size: 13px; font-weight: 600; margin: 2px 0 4px; }
        .subzero-chat-composer { display: flex; gap: 8px; }
        .subzero-chat-composer input {
          flex: 1;
          width: 0;
          min-width: 0;
          min-height: 44px;
          border: 1px solid var(--muted);
          border-radius: var(--radius);
          background: var(--surface);
          color: var(--ink);
          font: inherit;
          padding: 8px 10px;
        }
        .subzero-chat-composer button {
          background: var(--accent);
          color: var(--surface);
          border: 1px solid transparent;
          border-radius: var(--radius);
          padding: 8px 14px;
        }
        .subzero-chat button:not(:disabled) { cursor: pointer; }
        .subzero-chat button:disabled { color: var(--muted); }
        .subzero-chat-composer button:disabled { background: var(--bg); border-color: var(--line); }
      `}</style>
    </section>
  );
}

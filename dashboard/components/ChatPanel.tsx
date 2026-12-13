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
    <section className="subzero-chat" aria-labelledby="subzero-chat-heading">
      <header className="section-heading">
        <p className="eyebrow">Conversation</p>
        <h2 id="subzero-chat-heading">Chat</h2>
      </header>
      <div
        className="subzero-chat-log"
        data-empty={!messages.length}
        ref={conversation}
        role="log"
        aria-label="Conversation"
        tabIndex={messages.length ? 0 : undefined}
      >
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
          <div className="empty-chat">
            <h3>What should I cancel?</h3>
            <p>Tell me the service and your spending cap. I’ll show every step before anything changes.</p>
          </div>
        )}
      </div>
      <p className="subzero-chat-progress" role="status">
        {progress && <><span aria-hidden="true" />{progress}</>}
      </p>
      {error && <p className="subzero-chat-error" role="alert">{error}</p>}
      <div className="subzero-chat-controls">
        <div className="subzero-chat-suggestions">
          {suggestions.map((text) => (
            <button key={text} type="button" disabled={!!progress} onClick={() => void send(text)}>{text}</button>
          ))}
        </div>
        <form className="subzero-chat-composer" onSubmit={submit}>
          <label className="sr-only" htmlFor="subzero-chat-message">Message Subzero</label>
          <input
            className="input"
            id="subzero-chat-message"
            placeholder="Tell Subzero what to cancel"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            disabled={!!progress}
          />
          <button className="button" type="submit" disabled={!!progress || !draft.trim()}>Send</button>
        </form>
      </div>
    </section>
  );
}

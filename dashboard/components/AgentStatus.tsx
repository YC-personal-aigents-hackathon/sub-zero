"use client";

import { useEffect, useState } from "react";

const apiUrl = process.env.NEXT_PUBLIC_AGENT_API_URL ?? "http://localhost:8010";
const pollInterval = 15_000;

export default function AgentStatus() {
  const [online, setOnline] = useState<boolean | null>(null);

  useEffect(() => {
    let activeCheck: AbortController | null = null;

    async function checkHealth() {
      if (activeCheck) return;

      const controller = new AbortController();
      activeCheck = controller;
      const timeout = window.setTimeout(() => controller.abort(), 5_000);
      const response = await fetch(`${apiUrl.replace(/\/$/, "")}/health`, {
        cache: "no-store",
        signal: controller.signal,
      }).catch(() => null);
      window.clearTimeout(timeout);

      if (activeCheck === controller) {
        activeCheck = null;
        setOnline(response?.ok ?? false);
      }
    }

    void checkHealth();
    const timer = window.setInterval(checkHealth, pollInterval);
    return () => {
      window.clearInterval(timer);
      activeCheck?.abort();
      activeCheck = null;
    };
  }, []);

  return (
    <p className="agent-status" data-online={online} role="status">
      <span>
        {online === null ? (
          "Checking agent connection…"
        ) : online ? (
          "Agent online"
        ) : (
          <>
            Agent unreachable. Start it with{" "}
            <code>uv run uvicorn agent.runtime:app --port 8010</code>
          </>
        )}
      </span>
    </p>
  );
}

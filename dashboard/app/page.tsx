import Link from "next/link";
import AgentStatus from "@/components/AgentStatus";
import ApprovalCard from "@/components/ApprovalCard";
import ChatPanel from "@/components/ChatPanel";
import LedgerTable from "@/components/LedgerTable";
import LiveView from "@/components/LiveView";
import Replays from "@/components/Replays";
import Timeline from "@/components/Timeline";

export default function Home() {
  return (
    <div className="dashboard">
      <header className="dashboard-header">
        <div className="brand-row">
          <Link className="brand" href="/" aria-label="Subzero home">
            <svg className="brand-mark" viewBox="0 0 28 28" aria-hidden="true">
              <rect width="28" height="28" rx="5" fill="currentColor" />
              <path d="M17 10.5c-.7-.7-1.7-1-2.9-1-1.6 0-2.6.8-2.6 2s.9 1.6 2.7 2.1c1.8.5 2.8 1.1 2.8 2.5 0 1.4-1.2 2.4-3 2.4-1.4 0-2.5-.4-3.4-1.3" fill="none" stroke="white" strokeLinecap="round" strokeWidth="2.2" />
            </svg>
            Subzero
          </Link>
          <AgentStatus />
        </div>
        <h1>Cancel a subscription. The spending cap is enforced in code, and every decision is shown below.</h1>
      </header>
      <main className="dashboard-columns">
        <div className="dashboard-column">
          <ChatPanel />
          <ApprovalCard />
        </div>
        <aside className="dashboard-column dashboard-sidebar" aria-label="Subscription activity">
          <LedgerTable />
          <LiveView />
          <Timeline />
          <Replays />
        </aside>
      </main>
      <footer className="dashboard-footer">
        Subzero only acts within your limits. You can review each run.
      </footer>
    </div>
  );
}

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
        <div>
          <h1>Subzero</h1>
          <p className="muted">
            Cancel subscriptions and see proof that renewal is off.
          </p>
        </div>
        <AgentStatus />
      </header>
      <main className="dashboard-columns">
        <div className="dashboard-column">
          <ChatPanel />
          <ApprovalCard />
        </div>
        <div className="dashboard-column">
          <LedgerTable />
          <LiveView />
          <Timeline />
          <Replays />
        </div>
      </main>
    </div>
  );
}

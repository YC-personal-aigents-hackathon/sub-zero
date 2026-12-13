import ApprovalCard from "@/components/ApprovalCard";
import ChatPanel from "@/components/ChatPanel";
import LedgerTable from "@/components/LedgerTable";
import LiveView from "@/components/LiveView";
import Replays from "@/components/Replays";
import Timeline from "@/components/Timeline";

export default function Home() {
  return (
    <main style={{ maxWidth: 1240, margin: "0 auto", padding: "28px 24px 48px" }}>
      <header style={{ marginBottom: 24 }}>
        <h1>Subzero</h1>
        <p className="muted">Cancel a subscription. The spending cap is enforced in code, and every decision is shown below.</p>
      </header>
      <div style={{ display: "grid", gridTemplateColumns: "minmax(320px, 5fr) minmax(0, 7fr)", gap: "var(--gap)", alignItems: "start" }}>
        <div style={{ display: "grid", gap: "var(--gap)" }}>
          <ChatPanel />
          <ApprovalCard />
        </div>
        <div style={{ display: "grid", gap: "var(--gap)" }}>
          <LedgerTable />
          <LiveView />
          <Timeline />
          <Replays />
        </div>
      </div>
    </main>
  );
}

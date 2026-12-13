import { Suspense } from "react";
import SubscriptionDetail from "@/components/SubscriptionDetail";

export default function SubscriptionPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense fallback={<p role="status">Loading subscription…</p>}>
      <SubscriptionDetail params={params} />
    </Suspense>
  );
}

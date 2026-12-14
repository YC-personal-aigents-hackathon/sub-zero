import { money } from "@/lib/activity";
import type { Subscription } from "@/lib/types";

export function SubscriptionStatus({ status }: Pick<Subscription, "status">) {
  const label = status === "cancelled" ? "Cancelled" : status === "cancel-pending" ? "Waiting for your OK" : "Active";
  const tone = status === "cancelled" ? "verified" : status === "cancel-pending" ? "waiting" : "active";
  return <span className="status" data-tone={tone}>{label}</span>;
}

export function CapMeter({ subscription }: { subscription: Subscription }) {
  const price = Number(subscription.monthly_price);
  const cap = Number(subscription.cap);
  const cancelled = subscription.status === "cancelled";
  const over = !cancelled && price > cap;
  const scale = Math.max(price, cap, 0.01) / 0.92;

  return (
    <div className="cap-meter" data-over={over} data-cancelled={cancelled}>
      <span className="cap-caption">
        <strong>{money.format(cap)} cap</strong>
        <span>{cancelled ? "Cancelled" : over ? `${money.format(price - cap)} over` : "Within cap"}</span>
      </span>
      <div className="meter-track" aria-hidden="true">
        {!cancelled && <>
          <span className="meter-price" style={{ width: `${price / scale * 100}%` }} />
          <span className="meter-cap" style={{ left: `${cap / scale * 100}%` }} />
        </>}
      </div>
    </div>
  );
}

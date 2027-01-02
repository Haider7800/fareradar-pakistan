/** Anonymous Book-click beacon. Sends route, operator, price, mode and target domain only. */
export function trackClickout(event: {
  route: string;
  operator: string;
  price_pkr?: number | null;
  mode: "flight" | "bus" | "train" | "compare";
  target_url?: string | null;
  placement?: string;
}) {
  try {
    const body = JSON.stringify(event);
    if (navigator.sendBeacon) {
      const blob = new Blob([body], { type: "application/json" });
      if (navigator.sendBeacon("/api/clickout", blob)) return;
    }
    void fetch("/api/clickout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      keepalive: true,
    }).catch(() => undefined);
  } catch {
    // Tracking must never block booking.
  }
}

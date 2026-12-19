/** Razorpay Standard Checkout in the browser: load checkout.js once, open the payment window
 * for an order the api made. The api checks the signature (/billing/credits/verify). */
import type { CreditOrder, RazorpayResult } from "../api/billing";

const CHECKOUT_JS = "https://checkout.razorpay.com/v1/checkout.js";

interface RazorpayInstance {
  open: () => void;
  on: (event: "payment.failed", cb: (e: { error?: { description?: string } }) => void) => void;
}
declare global {
  interface Window {
    Razorpay?: new (options: Record<string, unknown>) => RazorpayInstance;
  }
}

let loading: Promise<void> | null = null;
export function loadCheckout(): Promise<void> {
  if (window.Razorpay) return Promise.resolve();
  loading ??= new Promise<void>((resolve, reject) => {
    const s = document.createElement("script");
    s.src = CHECKOUT_JS;
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => {
      loading = null;
      reject(new Error("Couldn't load Razorpay. Check your connection."));
    };
    document.body.appendChild(s);
  });
  return loading;
}

export function openCheckout(
  order: CreditOrder,
  who: { name: string; email: string },
  on: { paid: (r: RazorpayResult) => void; dismissed: () => void; failed: (message?: string) => void },
): void {
  if (!window.Razorpay) return;
  const rzp = new window.Razorpay({
    key: order.key_id,
    amount: order.amount_paise,
    currency: order.currency,
    order_id: order.order_id,
    name: "Vakta",
    description: order.name,
    prefill: who,
    theme: { color: getComputedStyle(document.documentElement).getPropertyValue("--vk-accent").trim() || "#7c5cff" },
    handler: on.paid,
    modal: { ondismiss: on.dismissed },
  });
  rzp.on("payment.failed", (e) => on.failed(e.error?.description));
  rzp.open();
}

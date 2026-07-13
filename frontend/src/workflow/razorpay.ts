import type { BillingOrderResponse } from "../api/types";

const CHECKOUT_SRC = "https://checkout.razorpay.com/v1/checkout.js";

interface CheckoutResult {
  razorpay_order_id: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
}

interface RazorpayConstructor {
  new (options: Record<string, unknown>): { open: () => void };
}

export async function openRazorpayCheckout(order: BillingOrderResponse) {
  await loadCheckout();
  return new Promise<CheckoutResult>((resolve, reject) => {
    const Razorpay = (window as typeof window & { Razorpay?: RazorpayConstructor }).Razorpay;
    if (!Razorpay) {
      reject(new Error("Razorpay Checkout did not load."));
      return;
    }
    const checkout = new Razorpay({
      key: order.key_id,
      amount: order.amount,
      currency: order.currency,
      name: order.name,
      description: order.description,
      order_id: order.razorpay_order_id,
      handler: resolve,
      modal: { ondismiss: () => reject(new Error("Payment was cancelled.")) },
      theme: { color: "#116a4d" },
    });
    checkout.open();
  });
}

function loadCheckout() {
  if ((window as typeof window & { Razorpay?: RazorpayConstructor }).Razorpay) {
    return Promise.resolve();
  }
  return new Promise<void>((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(`script[src="${CHECKOUT_SRC}"]`);
    if (existing) {
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener("error", () => {
        existing.remove();
        reject(new Error("Razorpay Checkout failed to load."));
      }, { once: true });
      return;
    }
    const script = document.createElement("script");
    script.src = CHECKOUT_SRC;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => {
      script.remove();
      reject(new Error("Razorpay Checkout failed to load."));
    };
    document.head.appendChild(script);
  });
}

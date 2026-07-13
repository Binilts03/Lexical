import { openRazorpayCheckout } from "./razorpay";

const order = {
  razorpay_order_id: "order_test_123",
  key_id: "rzp_test_public",
  amount: 50_000,
  currency: "INR",
  name: "Lexical",
  description: "Lexical Monthly subscription",
};

describe("Razorpay checkout loader", () => {
  afterEach(() => {
    document.querySelectorAll('script[src="https://checkout.razorpay.com/v1/checkout.js"]')
      .forEach((script) => script.remove());
    delete (window as typeof window & { Razorpay?: unknown }).Razorpay;
  });

  it("retries with a fresh script after a failed checkout load", async () => {
    const firstAttempt = openRazorpayCheckout(order);
    const firstScript = document.querySelector<HTMLScriptElement>(
      'script[src="https://checkout.razorpay.com/v1/checkout.js"]',
    );
    expect(firstScript).not.toBeNull();
    firstScript?.dispatchEvent(new Event("error"));

    await expect(firstAttempt).rejects.toThrow("Razorpay Checkout failed to load.");
    expect(firstScript?.isConnected).toBe(false);

    const retry = openRazorpayCheckout(order);
    const retryScript = document.querySelector<HTMLScriptElement>(
      'script[src="https://checkout.razorpay.com/v1/checkout.js"]',
    );
    expect(retryScript).not.toBeNull();
    expect(retryScript).not.toBe(firstScript);
    retryScript?.dispatchEvent(new Event("error"));

    await expect(retry).rejects.toThrow("Razorpay Checkout failed to load.");
  });
});

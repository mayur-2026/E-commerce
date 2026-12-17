import { useEffect, useMemo, useState } from "react";
import { CardElement, Elements, useElements, useStripe } from "@stripe/react-stripe-js";
import { loadStripe } from "@stripe/stripe-js";
import {
  ArrowLeft,
  CheckCircle2,
  CreditCard,
  Lock,
  ShoppingBag,
  ShieldCheck,
  Truck,
} from "lucide-react";
import { ApiError, api } from "../api/client";
import type {
  CartPricingSummary,
  CustomerPublic,
  GuestQuoteItem,
  GuestQuoteResponse,
  OrderPublic,
} from "../types/api";
import { formatCents } from "../utils/format";

interface CheckoutViewProps {
  onBackToStore: () => void;
  onOpenPolicy: () => void;
}

const TOKEN_STORAGE_KEY = "velora_customer_token";

interface SummaryLineItem {
  id: string;
  product_name: string;
  quantity: number;
  unit_price_cents: number;
  line_total_cents: number;
}

interface CheckoutSummary {
  key: string;
  mode: "cart" | "guest";
  cartId?: string;
  guestItems?: GuestQuoteItem[];
  items: SummaryLineItem[];
  pricing: CartPricingSummary;
}

interface SharedFormProps {
  token: string;
  customer: CustomerPublic | null;
  summary: CheckoutSummary;
  onOrderSuccess: (order: OrderPublic) => void;
  onBackToStore: () => void;
  onOpenPolicy: () => void;
  onUpdateGuestQuantity?: (nextQty: number) => void;
}

function parseGuestParamsFromSearch(search: string): GuestQuoteItem | null {
  const params = new URLSearchParams(search);
  const rawProduct = (
    params.get("product_id") ||
    params.get("sku") ||
    params.get("item_id") ||
    params.get("id") ||
    ""
  ).trim();
  if (!rawProduct) return null;
  const rawQty = Number.parseInt(params.get("quantity") || params.get("qty") || "1", 10);
  const quantity = Number.isFinite(rawQty) && rawQty > 0 ? Math.min(rawQty, 50) : 1;
  return { product_id: rawProduct, quantity };
}

function CheckoutLayout({
  isGuest,
  guestEmail,
  setGuestEmail,
  phone,
  setPhone,
  customer,
  summary,
  recipientName,
  setRecipientName,
  line1,
  setLine1,
  city,
  setCity,
  stateCode,
  setStateCode,
  postalCode,
  setPostalCode,
  country,
  setCountry,
  paymentSection,
  busy,
  submitDisabled,
  error,
  onSubmit,
  onBackToStore,
  onOpenPolicy,
  onUpdateGuestQuantity,
}: {
  isGuest: boolean;
  guestEmail: string;
  setGuestEmail: (v: string) => void;
  phone: string;
  setPhone: (v: string) => void;
  customer: CustomerPublic | null;
  summary: CheckoutSummary;
  recipientName: string;
  setRecipientName: (v: string) => void;
  line1: string;
  setLine1: (v: string) => void;
  city: string;
  setCity: (v: string) => void;
  stateCode: string;
  setStateCode: (v: string) => void;
  postalCode: string;
  setPostalCode: (v: string) => void;
  country: string;
  setCountry: (v: string) => void;
  paymentSection: React.ReactNode;
  busy: boolean;
  submitDisabled: boolean;
  error: string | null;
  onSubmit: (e: React.FormEvent) => void;
  onBackToStore: () => void;
  onOpenPolicy: () => void;
  onUpdateGuestQuantity?: (nextQty: number) => void;
}) {
  return (
    <form
      onSubmit={onSubmit}
      style={{
        display: "grid",
        gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))",
        gap: 24,
        alignItems: "start",
      }}
    >
      <div className="grid" style={{ gap: 20 }}>
        <div className="card">
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
            <Truck size={18} color="#2563eb" />
            <h2 style={{ margin: 0, fontSize: 18 }}>
              {isGuest ? "1. Contact & Delivery Address" : "1. Delivery Address"}
            </h2>
          </div>

          <div className="grid" style={{ gap: 12 }}>
            {isGuest && (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 10 }}>
                <div>
                  <label htmlFor="guest-email" style={{ fontSize: 12, fontWeight: 600 }}>
                    Email Address (for receipt)
                  </label>
                  <input
                    id="guest-email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    className="input"
                    placeholder="you@example.com"
                    value={guestEmail}
                    onChange={(e) => setGuestEmail(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <label htmlFor="guest-phone" style={{ fontSize: 12, fontWeight: 600 }}>
                    Phone Number (optional)
                  </label>
                  <input
                    id="guest-phone"
                    name="phone"
                    type="tel"
                    autoComplete="tel"
                    className="input"
                    placeholder="+1 555 010 9988"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                  />
                </div>
              </div>
            )}

            <div>
              <label htmlFor="recipient-name" style={{ fontSize: 12, fontWeight: 600 }}>
                Recipient Full Name
              </label>
              <input
                id="recipient-name"
                name="full_name"
                autoComplete="name"
                className="input"
                placeholder={customer?.full_name || "Full name"}
                value={recipientName}
                onChange={(e) => setRecipientName(e.target.value)}
                required
              />
            </div>
            <div>
              <label htmlFor="shipping-line1" style={{ fontSize: 12, fontWeight: 600 }}>
                Street Address
              </label>
              <input
                id="shipping-line1"
                name="street_address"
                autoComplete="street-address"
                className="input"
                value={line1}
                onChange={(e) => setLine1(e.target.value)}
                required
              />
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 90px 110px 80px", gap: 10 }}>
              <div>
                <label htmlFor="shipping-city" style={{ fontSize: 12, fontWeight: 600 }}>
                  City
                </label>
                <input
                  id="shipping-city"
                  name="city"
                  autoComplete="address-level2"
                  className="input"
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  required
                />
              </div>
              <div>
                <label htmlFor="shipping-state" style={{ fontSize: 12, fontWeight: 600 }}>
                  State
                </label>
                <input
                  id="shipping-state"
                  name="state"
                  autoComplete="address-level1"
                  className="input"
                  value={stateCode}
                  onChange={(e) => setStateCode(e.target.value)}
                  required
                />
              </div>
              <div>
                <label htmlFor="shipping-postal" style={{ fontSize: 12, fontWeight: 600 }}>
                  PIN / ZIP
                </label>
                <input
                  id="shipping-postal"
                  name="postal_code"
                  autoComplete="postal-code"
                  className="input"
                  value={postalCode}
                  onChange={(e) => setPostalCode(e.target.value)}
                  required
                />
              </div>
              <div>
                <label htmlFor="shipping-country" style={{ fontSize: 12, fontWeight: 600 }}>
                  Country
                </label>
                <input
                  id="shipping-country"
                  name="country"
                  autoComplete="country"
                  className="input"
                  maxLength={2}
                  value={country}
                  onChange={(e) => setCountry(e.target.value)}
                  required
                />
              </div>
            </div>
          </div>
        </div>

        <div className="card">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <CreditCard size={18} color="#2563eb" />
              <h2 style={{ margin: 0, fontSize: 18 }}>2. Payment Method</h2>
            </div>
            <span className="badge badge-green">
              <Lock size={12} /> Encrypted by Stripe
            </span>
          </div>
          {paymentSection}
        </div>
      </div>

      <div className="card" style={{ position: "sticky", top: 88 }}>
        <h2 style={{ margin: "0 0 14px", fontSize: 18 }}>Order Summary</h2>

        <div className="grid" style={{ gap: 10, marginBottom: 16 }}>
          {summary.items.map((item) => (
            <div
              key={item.id}
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                fontSize: 14,
                paddingBottom: 10,
                borderBottom: "1px solid var(--border)",
                gap: 8,
              }}
            >
              <div>
                <div style={{ fontWeight: 600 }}>{item.product_name}</div>
                <div style={{ fontSize: 12, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 8, marginTop: 2 }}>
                  <span>
                    Qty: {item.quantity} × {formatCents(item.unit_price_cents, summary.pricing.currency)}
                  </span>
                  {isGuest && summary.items.length === 1 && onUpdateGuestQuantity && (
                    <span style={{ display: "inline-flex", gap: 4 }}>
                      <button
                        type="button"
                        className="btn btn-sm"
                        style={{ padding: "1px 7px", minWidth: 24 }}
                        disabled={item.quantity <= 1 || busy}
                        onClick={() => onUpdateGuestQuantity(Math.max(1, item.quantity - 1))}
                      >
                        -
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        style={{ padding: "1px 7px", minWidth: 24 }}
                        disabled={busy}
                        onClick={() => onUpdateGuestQuantity(item.quantity + 1)}
                      >
                        +
                      </button>
                    </span>
                  )}
                </div>
              </div>
              <strong>{formatCents(item.line_total_cents, summary.pricing.currency)}</strong>
            </div>
          ))}
        </div>

        <div style={{ display: "grid", gap: 8, fontSize: 14, marginBottom: 16 }}>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <span>Subtotal ({summary.pricing.item_count} items)</span>
            <span>{formatCents(summary.pricing.subtotal_cents, summary.pricing.currency)}</span>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <span>Estimated Tax (8%)</span>
            <span>{formatCents(summary.pricing.tax_cents, summary.pricing.currency)}</span>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <span>Delivery</span>
            <span>
              {summary.pricing.shipping_cents === 0
                ? "Free"
                : formatCents(summary.pricing.shipping_cents, summary.pricing.currency)}
            </span>
          </div>
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              fontSize: 18,
              fontWeight: 700,
              borderTop: "1px solid var(--border)",
              paddingTop: 10,
              marginTop: 4,
            }}
          >
            <span>Total</span>
            <span>{formatCents(summary.pricing.total_cents, summary.pricing.currency)}</span>
          </div>
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        <button
          type="submit"
          className="btn btn-success"
          style={{ width: "100%", padding: "12px 16px", fontSize: 15 }}
          disabled={busy || submitDisabled}
        >
          <ShieldCheck size={17} />
          {busy
            ? "Processing Payment..."
            : `Pay ${formatCents(summary.pricing.total_cents, summary.pricing.currency)} & Place Order`}
        </button>
        <p style={{ margin: "10px 0 0", fontSize: 12, color: "var(--text-muted)", textAlign: "center" }}>
          By placing this order you agree to our{" "}
          <button type="button" className="link-btn" onClick={onOpenPolicy}>
            Cancellation &amp; Refund Policy
          </button>
          .
        </p>

        <button
          type="button"
          className="btn"
          style={{ width: "100%", marginTop: 10 }}
          onClick={onBackToStore}
        >
          <ArrowLeft size={15} /> Return to Storefront
        </button>
      </div>
    </form>
  );
}

function buildShippingPayload(
  recipientName: string,
  line1: string,
  city: string,
  stateCode: string,
  postalCode: string,
  country: string,
  fallbackName: string,
) {
  return {
    recipient_name: recipientName.trim() || fallbackName,
    line1: line1.trim(),
    city: city.trim(),
    state: stateCode.trim(),
    postal_code: postalCode.trim(),
    country: country.trim().toUpperCase(),
  };
}

function StripeCheckoutForm({
  token,
  customer,
  summary,
  onOrderSuccess,
  onBackToStore,
  onOpenPolicy,
  onUpdateGuestQuantity,
}: SharedFormProps) {
  const stripe = useStripe();
  const elements = useElements();
  const isGuest = summary.mode === "guest";

  const [guestEmail, setGuestEmail] = useState(customer?.email || "");
  const [phone, setPhone] = useState(customer?.phone || "");
  const [recipientName, setRecipientName] = useState(customer?.full_name || "");
  const [line1, setLine1] = useState("221B Residency Road");
  const [city, setCity] = useState("Bengaluru");
  const [stateCode, setStateCode] = useState("KA");
  const [postalCode, setPostalCode] = useState("560001");
  const [country, setCountry] = useState("IN");
  const [idempotencyKey] = useState(() => `web-${summary.key}-${Date.now()}`);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (!stripe || !elements) {
        throw new Error("Stripe payment form is still loading. Please wait a moment.");
      }
      const cardElement = elements.getElement(CardElement);
      if (!cardElement) {
        throw new Error("Card input is not ready.");
      }
      const billingName = recipientName.trim() || customer?.full_name || guestEmail.trim() || "Guest Customer";
      const billingEmail = (isGuest ? guestEmail : customer?.email || guestEmail).trim();

      const { error: pmError, paymentMethod } = await stripe.createPaymentMethod({
        type: "card",
        card: cardElement,
        billing_details: {
          name: billingName,
          email: billingEmail || undefined,
        },
      });
      if (pmError || !paymentMethod) {
        throw new Error(pmError?.message || "Failed to validate card details.");
      }

      const shipping = buildShippingPayload(
        recipientName,
        line1,
        city,
        stateCode,
        postalCode,
        country,
        billingName,
      );

      const order = isGuest
        ? await api.guestCheckout(idempotencyKey, {
            items: summary.guestItems || [],
            email: billingEmail,
            phone: phone.trim() || undefined,
            payment_method: paymentMethod.id,
            shipping_address: shipping,
            notes: "Velora guest checkout",
          })
        : await api.customerCheckout(token, idempotencyKey, {
            cart_id: summary.cartId,
            payment_method: paymentMethod.id,
            shipping_address: shipping,
            notes: "Velora storefront checkout",
          });
      onOrderSuccess(order);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : "Payment failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <CheckoutLayout
      isGuest={isGuest}
      guestEmail={guestEmail}
      setGuestEmail={setGuestEmail}
      phone={phone}
      setPhone={setPhone}
      customer={customer}
      summary={summary}
      recipientName={recipientName}
      setRecipientName={setRecipientName}
      line1={line1}
      setLine1={setLine1}
      city={city}
      setCity={setCity}
      stateCode={stateCode}
      setStateCode={setStateCode}
      postalCode={postalCode}
      setPostalCode={setPostalCode}
      country={country}
      setCountry={setCountry}
      busy={busy}
      submitDisabled={!stripe}
      error={error}
      onSubmit={(e) => void handleSubmit(e)}
      onBackToStore={onBackToStore}
      onOpenPolicy={onOpenPolicy}
      onUpdateGuestQuantity={onUpdateGuestQuantity}
      paymentSection={
        <div>
          <div
            style={{
              border: "1px solid var(--border)",
              borderRadius: 10,
              padding: "14px 12px",
              background: "#ffffff",
              marginBottom: 10,
            }}
          >
            <CardElement
              options={{
                style: {
                  base: {
                    fontSize: "15px",
                    color: "#0f172a",
                    fontFamily: "Inter, sans-serif",
                    "::placeholder": { color: "#94a3b8" },
                  },
                  invalid: { color: "#b91c1c" },
                },
              }}
            />
          </div>
          <p style={{ margin: 0, fontSize: 12, color: "var(--text-muted)" }}>
            Stripe Test Mode active: enter card <span className="mono">4242 4242 4242 4242</span>, any future expiry, and any 3-digit CVC.
          </p>
        </div>
      }
    />
  );
}

function FallbackCheckoutForm({
  token,
  customer,
  summary,
  onOrderSuccess,
  onBackToStore,
  onOpenPolicy,
  onUpdateGuestQuantity,
}: SharedFormProps) {
  const isGuest = summary.mode === "guest";

  const [guestEmail, setGuestEmail] = useState(customer?.email || "");
  const [phone, setPhone] = useState(customer?.phone || "");
  const [recipientName, setRecipientName] = useState(customer?.full_name || "");
  const [line1, setLine1] = useState("221B Residency Road");
  const [city, setCity] = useState("Bengaluru");
  const [stateCode, setStateCode] = useState("KA");
  const [postalCode, setPostalCode] = useState("560001");
  const [country, setCountry] = useState("IN");
  const [paymentMethod, setPaymentMethod] = useState("pm_card_visa");
  const [idempotencyKey] = useState(() => `web-${summary.key}-${Date.now()}`);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const billingName = recipientName.trim() || customer?.full_name || guestEmail.trim() || "Guest Customer";
      const billingEmail = (isGuest ? guestEmail : customer?.email || guestEmail).trim();
      const shipping = buildShippingPayload(
        recipientName,
        line1,
        city,
        stateCode,
        postalCode,
        country,
        billingName,
      );
      const order = isGuest
        ? await api.guestCheckout(idempotencyKey, {
            items: summary.guestItems || [],
            email: billingEmail,
            phone: phone.trim() || undefined,
            payment_method: paymentMethod,
            shipping_address: shipping,
            notes: "Velora guest checkout",
          })
        : await api.customerCheckout(token, idempotencyKey, {
            cart_id: summary.cartId,
            payment_method: paymentMethod,
            shipping_address: shipping,
            notes: "Velora storefront checkout",
          });
      onOrderSuccess(order);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : "Payment failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <CheckoutLayout
      isGuest={isGuest}
      guestEmail={guestEmail}
      setGuestEmail={setGuestEmail}
      phone={phone}
      setPhone={setPhone}
      customer={customer}
      summary={summary}
      recipientName={recipientName}
      setRecipientName={setRecipientName}
      line1={line1}
      setLine1={setLine1}
      city={city}
      setCity={setCity}
      stateCode={stateCode}
      setStateCode={setStateCode}
      postalCode={postalCode}
      setPostalCode={setPostalCode}
      country={country}
      setCountry={setCountry}
      busy={busy}
      submitDisabled={false}
      error={error}
      onSubmit={(e) => void handleSubmit(e)}
      onBackToStore={onBackToStore}
      onOpenPolicy={onOpenPolicy}
      onUpdateGuestQuantity={onUpdateGuestQuantity}
      paymentSection={
        <div>
          <label style={{ fontSize: 12, fontWeight: 600 }}>Select Test Payment Method</label>
          <select
            className="select"
            value={paymentMethod}
            onChange={(e) => setPaymentMethod(e.target.value)}
          >
            <option value="pm_card_visa">Visa ending in 4242 (Succeeds)</option>
            <option value="pm_card_mastercard">Mastercard ending in 4444 (Succeeds)</option>
            <option value="pm_card_chargeDeclined">Test Declined Card</option>
          </select>
        </div>
      }
    />
  );
}

export function CheckoutView({ onBackToStore, onOpenPolicy }: CheckoutViewProps) {
  const [token, setToken] = useState<string>(() => localStorage.getItem(TOKEN_STORAGE_KEY) || "");
  const [customer, setCustomer] = useState<CustomerPublic | null>(null);
  const [summary, setSummary] = useState<CheckoutSummary | null>(null);
  const [guestParam, setGuestParam] = useState<GuestQuoteItem | null>(() =>
    parseGuestParamsFromSearch(window.location.search),
  );
  const [publishableKey, setPublishableKey] = useState("");
  const [completedOrder, setCompletedOrder] = useState<OrderPublic | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authBusy, setAuthBusy] = useState(false);

  const stripePromise = useMemo(
    () => (publishableKey ? loadStripe(publishableKey) : null),
    [publishableKey],
  );

  useEffect(() => {
    void (async () => {
      setLoading(true);
      setError(null);
      try {
        const cfg = await api.getPaymentConfig();
        setPublishableKey(cfg.stripe_publishable_key || "");

        if (token) {
          try {
            const me = await api.customerMe(token);
            setCustomer(me);
            if (!guestParam) {
              const activeCart = await api.customerGetCart(token);
              setSummary({
                key: activeCart.id,
                mode: "cart",
                cartId: activeCart.id,
                items: activeCart.items.map((item) => ({
                  id: item.id,
                  product_name: item.product_name,
                  quantity: item.quantity,
                  unit_price_cents: item.unit_price_cents,
                  line_total_cents: item.line_total_cents,
                })),
                pricing: activeCart.pricing,
              });
            }
          } catch {
            localStorage.removeItem(TOKEN_STORAGE_KEY);
            setToken("");
            setCustomer(null);
          }
        }

        if (guestParam) {
          const quote: GuestQuoteResponse = await api.guestQuote([guestParam]);
          setSummary({
            key: `guest-${guestParam.product_id}-${guestParam.quantity}`,
            mode: "guest",
            guestItems: [guestParam],
            items: quote.items.map((item) => ({
              id: item.product_id,
              product_name: item.product_name,
              quantity: item.quantity,
              unit_price_cents: item.unit_price_cents,
              line_total_cents: item.line_total_cents,
            })),
            pricing: quote.pricing,
          });
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to initialize checkout.");
      } finally {
        setLoading(false);
      }
    })();
  }, [token, guestParam]);

  const handleUpdateGuestQuantity = (nextQty: number) => {
    if (!guestParam) return;
    const clamped = Math.max(1, Math.min(nextQty, 50));
    const nextUrl = new URL(window.location.href);
    nextUrl.searchParams.set("quantity", String(clamped));
    window.history.replaceState({}, "", `${nextUrl.pathname}${nextUrl.search}`);
    setGuestParam({ product_id: guestParam.product_id, quantity: clamped });
  };

  const handleSignIn = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthBusy(true);
    setError(null);
    try {
      const res = await api.customerLogin({ email, password });
      localStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
      setToken(res.access_token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed.");
    } finally {
      setAuthBusy(false);
    }
  };

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand" style={{ cursor: "pointer" }} onClick={onBackToStore}>
            <div className="brand-icon" style={{ background: "linear-gradient(135deg, #2563eb, #1d4ed8)" }}>
              <ShoppingBag size={20} />
            </div>
            <div>
              <div className="brand-title">Velora Checkout</div>
              <div className="brand-sub">Secure Payment &amp; Delivery</div>
            </div>
          </div>
          <button type="button" className="btn btn-sm" onClick={onBackToStore}>
            <ArrowLeft size={15} /> Back to Store
          </button>
        </div>
      </header>

      <main className="main-container">
        {loading ? (
          <div className="card">Loading checkout...</div>
        ) : completedOrder ? (
          <div className="card" style={{ maxWidth: 640, margin: "24px auto", padding: 28 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 12 }}>
              <CheckCircle2 size={28} color="#15803d" />
              <div>
                <h2 style={{ margin: 0 }}>Order Confirmed!</h2>
                <div className="mono" style={{ fontSize: 13, color: "var(--text-muted)" }}>
                  Order #{completedOrder.order_number}
                </div>
              </div>
            </div>
            <p style={{ fontSize: 14, color: "var(--text-muted)" }}>
              Thank you for shopping with Velora. Your payment has been verified and your order is being prepared for dispatch.{" "}
              {completedOrder.guest_email ? (
                <span>
                  Confirmation sent to <span className="mono">{completedOrder.guest_email}</span>.{" "}
                </span>
              ) : (
                <span>You can request a refund from Your Orders. The store reviews it and issues the refund. </span>
              )}
              <button type="button" className="link-btn" onClick={onOpenPolicy}>
                Cancellation &amp; Refund Policy
              </button>
            </p>
            <div
              style={{
                background: "var(--surface-subtle)",
                borderRadius: 10,
                padding: 14,
                marginBottom: 18,
                fontSize: 14,
                display: "grid",
                gap: 6,
              }}
            >
              <div>
                <strong>Total Paid:</strong>{" "}
                {formatCents(completedOrder.total_cents, completedOrder.currency)}
              </div>
              <div>
                <strong>Payment Status:</strong> {completedOrder.payment_status}
              </div>
              {completedOrder.stripe_payment_intent_id && (
                <div>
                  <strong>Stripe Payment ID:</strong>{" "}
                  <span className="mono">{completedOrder.stripe_payment_intent_id}</span>
                </div>
              )}
              <div>
                <strong>Items:</strong>{" "}
                {completedOrder.items.map((i) => `${i.quantity}× ${i.product_name}`).join(", ")}
              </div>
            </div>
            <button type="button" className="btn btn-primary" onClick={onBackToStore}>
              Continue Shopping
            </button>
          </div>
        ) : !summary && !customer ? (
          <div className="card" style={{ maxWidth: 440, margin: "32px auto", padding: 24 }}>
            <h2 style={{ margin: "0 0 8px" }}>Sign In to Checkout</h2>
            <p style={{ margin: "0 0 16px", fontSize: 14, color: "var(--text-muted)" }}>
              Sign in to checkout your saved bag, or click Buy Now on any product for instant guest checkout.
            </p>
            {error && <div className="alert alert-error">{error}</div>}
            <form className="grid" style={{ gap: 12 }} onSubmit={(e) => void handleSignIn(e)}>
              <input
                type="email"
                className="input"
                placeholder="Email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
              <input
                type="password"
                className="input"
                placeholder="Password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
              <button type="submit" className="btn btn-primary" disabled={authBusy}>
                Sign In
              </button>
            </form>
            <button
              type="button"
              className="btn"
              style={{ width: "100%", marginTop: 10 }}
              onClick={onBackToStore}
            >
              Return to Storefront
            </button>
          </div>
        ) : !summary || summary.items.length === 0 ? (
          <div className="card" style={{ maxWidth: 520, margin: "32px auto", textAlign: "center", padding: 28 }}>
            <h2 style={{ margin: "0 0 8px" }}>
              {error ? "Unable to Load Product" : "Your Shopping Bag is Empty"}
            </h2>
            <p style={{ margin: "0 0 18px", color: "var(--text-muted)" }}>
              {error || "Add products from the storefront before checking out."}
            </p>
            <button type="button" className="btn btn-primary" onClick={onBackToStore}>
              Browse Products
            </button>
          </div>
        ) : stripePromise ? (
          <Elements stripe={stripePromise}>
            <StripeCheckoutForm
              token={token}
              customer={customer}
              summary={summary}
              onOrderSuccess={setCompletedOrder}
              onBackToStore={onBackToStore}
              onOpenPolicy={onOpenPolicy}
              onUpdateGuestQuantity={guestParam ? handleUpdateGuestQuantity : undefined}
            />
          </Elements>
        ) : (
          <FallbackCheckoutForm
            token={token}
            customer={customer}
            summary={summary}
            onOrderSuccess={setCompletedOrder}
            onBackToStore={onBackToStore}
            onOpenPolicy={onOpenPolicy}
            onUpdateGuestQuantity={guestParam ? handleUpdateGuestQuantity : undefined}
          />
        )}
      </main>

      <footer className="footer">
        <div className="footer-inner">
          <div>Request a refund from Your Orders. The store reviews it and issues the refund.</div>
          <button type="button" className="link-btn" onClick={onOpenPolicy}>
            Cancellation &amp; Refund Policy
          </button>
        </div>
      </footer>
    </>
  );
}

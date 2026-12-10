import { ArrowLeft, ShoppingBag } from "lucide-react";

interface CancellationRefundPolicyViewProps {
  onBackToStore: () => void;
}

const SUPPORT_EMAIL = "support@velora-shop.com";

export function CancellationRefundPolicyView({ onBackToStore }: CancellationRefundPolicyViewProps) {
  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand" style={{ cursor: "pointer" }} onClick={onBackToStore}>
            <div className="brand-icon" style={{ background: "linear-gradient(135deg, #2563eb, #1d4ed8)" }}>
              <ShoppingBag size={20} />
            </div>
            <div>
              <div className="brand-title" style={{ fontSize: 18, letterSpacing: "-0.02em" }}>
                Velora
              </div>
              <div className="brand-sub">Electronics · Fashion · Everyday Essentials</div>
            </div>
          </div>
          <button type="button" className="btn btn-sm" onClick={onBackToStore}>
            <ArrowLeft size={15} /> Back to Store
          </button>
        </div>
      </header>

      <main className="main-container">
        <article className="card policy-page">
          <p className="policy-kicker">Customer care</p>
          <h1>Cancellation &amp; Refund Policy</h1>
          <p className="policy-updated">Effective December 10, 2026</p>
          <p className="policy-lead">
            This policy covers every Velora order, whether you place it on this website or an assistant
            places it for you. Cancel before we ship for a full refund, or return most items within 30
            days of delivery.
          </p>

          <div className="policy-highlights">
            <div className="policy-highlight">
              <strong>Cancel before dispatch</strong>
              <span>Unshipped orders can be cancelled for a refund of everything you paid.</span>
            </div>
            <div className="policy-highlight">
              <strong>30-day returns</strong>
              <span>Most unused items can be returned within 30 days of delivery.</span>
            </div>
            <div className="policy-highlight">
              <strong>Original payment method</strong>
              <span>Approved refunds go back to the card or method used at checkout.</span>
            </div>
          </div>

          <h2>1. Cancelling an order</h2>
          <p>
            You can cancel an order until it leaves our warehouse. After we hand it to the carrier, use
            the return process in section 2.
          </p>
          <ul>
            <li>
              If we have not captured payment yet, including orders waiting for approval, we cancel the
              order and you are not charged.
            </li>
            <li>
              If payment has already been captured and the order has not shipped, we cancel it, return
              the items to stock, and refund the full amount paid. That includes the merchandise, tax,
              and any shipping charge shown on the order.
            </li>
            <li>
              A completed cancellation shows as <strong>cancelled</strong>, and a captured payment shows
              as <strong>refunded</strong>.
            </li>
          </ul>

          <h2>2. Returns after delivery</h2>
          <p>You may return most items within 30 days of the delivery date when all of the following are true:</p>
          <ul>
            <li>The item is unused and in the condition you received it.</li>
            <li>Original packaging, tags, and accessories are included.</li>
            <li>You can share the order number from Your Orders.</li>
          </ul>
          <p>We cannot accept a return when:</p>
          <ul>
            <li>The item has been used, washed, damaged after delivery, or is missing parts or packaging needed to resell it.</li>
            <li>The request arrives more than 30 days after delivery, unless the item is defective, damaged in transit, or not what you ordered.</li>
            <li>The product page marked the item as final sale.</li>
          </ul>

          <h2>3. Refunds</h2>
          <ul>
            <li>
              <strong>Cancelled before shipment:</strong> full refund of the merchandise, tax, and shipping
              charged on that order.
            </li>
            <li>
              <strong>Standard return:</strong> refund of the merchandise price and tax after we receive and
              inspect the return. The original shipping charge is not refunded, and you pay the cost of
              sending the item back.
            </li>
            <li>
              <strong>Our mistake:</strong> if the item is defective, damaged in transit, or not what you
              ordered, we refund the full amount you paid, including shipping, and we cover the return.
            </li>
            <li>
              Refunds are sent to the original payment method. Banks usually show them within 5 to 10
              business days after we issue the refund.
            </li>
          </ul>

          <h2>4. How to request a cancellation or return</h2>
          <ol style={{ margin: "8px 0 0", paddingLeft: 18 }}>
            <li>Sign in and open <strong>Your Orders</strong> to copy the order number.</li>
            <li>
              Email{" "}
              <a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a> with the subject “Cancel order” or
              “Return request”, and include the order number.
            </li>
            <li>
              For a damaged, defective, or incorrect item, add a short description. Photos help us resolve
              it faster.
            </li>
          </ol>
          <p>We reply within 2 business days with the next step and update the order once the cancellation or refund is complete.</p>

          <div className="policy-note">
            <p>
              Questions about an order you already placed? Write to{" "}
              <a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a> and include your order number.
            </p>
            <a className="btn btn-primary btn-sm" href={`mailto:${SUPPORT_EMAIL}?subject=Order%20help`}>
              Email Velora support
            </a>
          </div>
        </article>
      </main>

      <footer className="footer">
        <div className="footer-inner">
          <div>
            <strong>Velora Commerce</strong> · Secure payments, fast dispatch, easy returns.
          </div>
          <button type="button" className="link-btn" onClick={onBackToStore}>
            Continue shopping
          </button>
        </div>
      </footer>
    </>
  );
}

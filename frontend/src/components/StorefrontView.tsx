import { useEffect, useState } from "react";
import {
  CheckCircle2,
  CreditCard,
  LogOut,
  PackageCheck,
  Search,
  ShieldCheck,
  ShoppingBag,
  ShoppingCart,
  Star,
  Trash2,
  Truck,
  User,
  X,
} from "lucide-react";
import { api } from "../api/client";
import type {
  CartResponse,
  CategorySummary,
  CustomerPublic,
  OrderPublic,
  ProductPublic,
} from "../types/api";
import { formatCents, formatDateTime } from "../utils/format";

interface StorefrontViewProps {
  onOpenAdmin: () => void;
  onOpenCheckout: () => void;
  onOpenPolicy: () => void;
}

const TOKEN_STORAGE_KEY = "velora_customer_token";

export function StorefrontView({ onOpenAdmin, onOpenCheckout, onOpenPolicy }: StorefrontViewProps) {
  const [products, setProducts] = useState<ProductPublic[]>([]);
  const [categories, setCategories] = useState<CategorySummary[]>([]);
  const [query, setQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("");
  const [inStockOnly, setInStockOnly] = useState(false);
  const [sortBy, setSortBy] = useState("newest");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Customer session + cart + orders
  const [token, setToken] = useState<string>(() => localStorage.getItem(TOKEN_STORAGE_KEY) || "");
  const [customer, setCustomer] = useState<CustomerPublic | null>(null);
  const [cart, setCart] = useState<CartResponse | null>(null);
  const [orders, setOrders] = useState<OrderPublic[]>([]);

  // Modals / Drawers
  const [selectedProduct, setSelectedProduct] = useState<ProductPublic | null>(null);
  const [detailQty, setDetailQty] = useState(1);
  const [showAuthModal, setShowAuthModal] = useState(false);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authEmail, setAuthEmail] = useState("");
  const [authName, setAuthName] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [showCartDrawer, setShowCartDrawer] = useState(false);
  const [showOrdersModal, setShowOrdersModal] = useState(false);
  const [refundOrderId, setRefundOrderId] = useState<string | null>(null);
  const [refundReason, setRefundReason] = useState("");
  const [busy, setBusy] = useState(false);

  const loadCatalog = async () => {
    setLoading(true);
    setError(null);
    try {
      const [prodResp, catResp] = await Promise.all([
        api.listStorefrontProducts({
          q: query.trim() || undefined,
          category: selectedCategory || undefined,
          in_stock_only: inStockOnly,
          sort_by: sortBy,
        }),
        api.listStorefrontCategories(),
      ]);
      setProducts(prodResp.items);
      setCategories(catResp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load products.");
    } finally {
      setLoading(false);
    }
  };

  const loadCustomerState = async (activeToken: string) => {
    if (!activeToken) {
      setCustomer(null);
      setCart(null);
      setOrders([]);
      return;
    }
    try {
      const [me, activeCart, orderList] = await Promise.all([
        api.customerMe(activeToken),
        api.customerGetCart(activeToken),
        api.customerListOrders(activeToken),
      ]);
      setCustomer(me);
      setCart(activeCart);
      setOrders(orderList.items);
    } catch {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
      setToken("");
      setCustomer(null);
      setCart(null);
      setOrders([]);
    }
  };

  useEffect(() => {
    void loadCatalog();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedCategory, inStockOnly, sortBy]);

  useEffect(() => {
    void loadCustomerState(token);
  }, [token]);

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res =
        authMode === "register"
          ? await api.customerRegister({
              email: authEmail,
              full_name: authName,
              password: authPassword,
            })
          : await api.customerLogin({
              email: authEmail,
              password: authPassword,
            });
      localStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
      setToken(res.access_token);
      setShowAuthModal(false);
      setNotice(`Welcome back, ${res.customer.full_name}!`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleQuickGuestAccount = async () => {
    setBusy(true);
    setError(null);
    const demoEmail = "aarav.sharma@velora-shop.com";
    const demoPassword = "VeloraShopper123!";
    try {
      let res;
      try {
        res = await api.customerLogin({ email: demoEmail, password: demoPassword });
      } catch {
        res = await api.customerRegister({
          email: demoEmail,
          full_name: "Aarav Sharma",
          password: demoPassword,
        });
      }
      localStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
      setToken(res.access_token);
      setShowAuthModal(false);
      setNotice(`Signed in as ${res.customer.full_name}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleRequestRefund = async (orderId: string) => {
    if (!token) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await api.customerRequestRefund(token, orderId, refundReason);
      setOrders((current) => current.map((order) => (order.id === updated.id ? updated : order)));
      setRefundOrderId(null);
      setRefundReason("");
      setNotice(`Refund requested for ${updated.order_number}. The store will issue it.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not request a refund.");
    } finally {
      setBusy(false);
    }
  };

  const handleLogout = () => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    setToken("");
    setCustomer(null);
    setCart(null);
    setOrders([]);
    setNotice("You have signed out.");
  };

  const handleAddToCart = async (
    product: ProductPublic,
    quantity = 1,
    goToCheckout = false,
  ) => {
    if (!token) {
      setShowAuthModal(true);
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await api.customerAddCartItem(token, product.id, quantity);
      setCart(updated);
      if (goToCheckout) {
        onOpenCheckout();
        return;
      }
      setShowCartDrawer(true);
      setNotice(`Added "${product.name}" to your bag.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add item to bag.");
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateQty = async (itemId: string, quantity: number) => {
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      const updated =
        quantity <= 0
          ? await api.customerRemoveCartItem(token, itemId)
          : await api.customerUpdateCartItem(token, itemId, quantity);
      setCart(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update quantity.");
    } finally {
      setBusy(false);
    }
  };

  const cartItemCount = cart?.pricing.item_count ?? 0;

  return (
    <>
      {/* Standard Consumer E-Commerce Header */}
      <header className="topbar">
        <div className="topbar-inner">
          <div
            className="brand"
            style={{ cursor: "pointer" }}
            onClick={() => {
              setSelectedCategory("");
              setQuery("");
            }}
          >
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

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void loadCatalog();
            }}
            style={{ flex: "1 1 320px", maxWidth: 480, display: "flex", gap: 8 }}
          >
            <div style={{ flex: 1, position: "relative" }}>
              <Search
                size={16}
                style={{
                  position: "absolute",
                  left: 12,
                  top: "50%",
                  transform: "translateY(-50%)",
                  color: "var(--text-muted)",
                }}
              />
              <input
                className="input"
                style={{ paddingLeft: 36 }}
                placeholder="Search smartphones, audio, shoes, watches..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <button type="submit" className="btn btn-primary">
              Search
            </button>
          </form>

          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            {customer ? (
              <>
                <span className="badge badge-slate" style={{ padding: "6px 12px" }}>
                  <User size={14} /> {customer.full_name}
                </span>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setShowOrdersModal(true)}
                >
                  <PackageCheck size={15} /> Orders ({orders.length})
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => setShowCartDrawer(true)}
                >
                  <ShoppingCart size={15} /> Bag ({cartItemCount})
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={handleLogout}
                  title="Sign out"
                >
                  <LogOut size={14} />
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    setAuthMode("login");
                    setShowAuthModal(true);
                  }}
                >
                  <User size={15} /> Sign In
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => {
                    setAuthMode("register");
                    setShowAuthModal(true);
                  }}
                >
                  Create Account
                </button>
              </>
            )}
          </div>
        </div>
      </header>

      <main className="main-container">
        {/* Promotional Hero Banner */}
        <div
          className="card"
          style={{
            marginBottom: 20,
            padding: "26px 28px",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 16,
            background: "linear-gradient(120deg, #0f172a 0%, #1e3a8a 65%, #2563eb 100%)",
            color: "#ffffff",
            border: "none",
          }}
        >
          <div style={{ maxWidth: 640 }}>
            <div
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 6,
                background: "rgba(255,255,255,0.14)",
                padding: "4px 10px",
                borderRadius: 999,
                fontSize: 12,
                fontWeight: 600,
                marginBottom: 10,
              }}
            >
              <Truck size={14} /> Free Delivery on Orders Above $50
            </div>
            <h1 style={{ margin: "0 0 6px", fontSize: 26, lineHeight: 1.2 }}>
              New Season Tech, Smartphones &amp; Lifestyle Essentials
            </h1>
            <p style={{ margin: 0, fontSize: 14, color: "#dbeafe" }}>
              Explore verified Samsung Galaxy 5G smartphones, studio audio, ergonomic workspace gear, and everyday fashion—delivered straight to your door.
            </p>
          </div>

          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn"
              style={{ background: "#ffffff", color: "#0f172a", border: "none", fontWeight: 600 }}
              onClick={() => setSelectedCategory("smartphones")}
            >
              Shop Smartphones
            </button>
            <button
              type="button"
              className="btn"
              style={{
                background: "rgba(255,255,255,0.14)",
                color: "#ffffff",
                border: "1px solid rgba(255,255,255,0.28)",
              }}
              onClick={() => setSelectedCategory("fashion")}
            >
              Explore Fashion
            </button>
          </div>
        </div>

        {/* Category Filter Bar + Sort */}
        <div
          className="card"
          style={{
            marginBottom: 20,
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 12,
            padding: "14px 18px",
          }}
        >
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button
              type="button"
              className={`btn btn-sm ${selectedCategory === "" ? "btn-primary" : ""}`}
              onClick={() => setSelectedCategory("")}
            >
              All ({categories.reduce((sum, c) => sum + c.product_count, 0)})
            </button>
            {categories.map((c) => (
              <button
                key={c.category}
                type="button"
                className={`btn btn-sm ${selectedCategory === c.category ? "btn-primary" : ""}`}
                style={{ textTransform: "capitalize" }}
                onClick={() => setSelectedCategory(c.category)}
              >
                {c.category} ({c.product_count})
              </button>
            ))}
          </div>

          <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
            <label
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 6,
                fontSize: 13,
                cursor: "pointer",
              }}
            >
              <input
                type="checkbox"
                checked={inStockOnly}
                onChange={(e) => setInStockOnly(e.target.checked)}
              />
              In stock only
            </label>
            <select
              className="select"
              style={{ width: 175 }}
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
            >
              <option value="newest">Featured</option>
              <option value="price_asc">Price: Low to High</option>
              <option value="price_desc">Price: High to Low</option>
              <option value="name_asc">Name: A to Z</option>
            </select>
          </div>
        </div>

        {error && <div className="alert alert-error">{error}</div>}
        {notice && <div className="alert alert-success">{notice}</div>}

        {/* Product Grid */}
        {loading ? (
          <div className="card">Loading products...</div>
        ) : products.length === 0 ? (
          <div className="card">
            <p style={{ margin: 0, color: "var(--text-muted)" }}>
              No products matched your search. Try clearing filters or checking another category.
            </p>
          </div>
        ) : (
          <div className="grid grid-products">
            {products.map((product) => {
              const rating = product.attributes?.rating;
              const brand = product.attributes?.brand;
              return (
                <div
                  key={product.id}
                  className="card"
                  style={{
                    padding: 0,
                    overflow: "hidden",
                    display: "flex",
                    flexDirection: "column",
                    justifyContent: "space-between",
                  }}
                >
                  <div>
                    <div
                      style={{
                        background: "#0f172a",
                        aspectRatio: "400 / 230",
                        overflow: "hidden",
                        cursor: "pointer",
                      }}
                      onClick={() => {
                        setDetailQty(1);
                        setSelectedProduct(product);
                      }}
                    >
                      {product.image_url ? (
                        <img
                          src={product.image_url}
                          alt={product.name}
                          style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }}
                        />
                      ) : (
                        <div
                          style={{
                            width: "100%",
                            height: "100%",
                            display: "grid",
                            placeItems: "center",
                            color: "#94a3b8",
                            fontSize: 13,
                          }}
                        >
                          {product.name}
                        </div>
                      )}
                    </div>

                    <div style={{ padding: "14px 16px 10px" }}>
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          marginBottom: 8,
                          gap: 8,
                        }}
                      >
                        <span className="badge badge-blue" style={{ textTransform: "capitalize" }}>
                          {product.category}
                        </span>
                        {typeof rating === "number" && (
                          <span
                            style={{
                              display: "inline-flex",
                              alignItems: "center",
                              gap: 4,
                              fontSize: 12,
                              fontWeight: 600,
                              color: "#b45309",
                            }}
                          >
                            <Star size={13} fill="#f59e0b" color="#f59e0b" />
                            {rating.toFixed(1)}
                          </span>
                        )}
                      </div>

                      <h3
                        style={{ margin: "0 0 4px", fontSize: 15, cursor: "pointer" }}
                        onClick={() => {
                          setDetailQty(1);
                          setSelectedProduct(product);
                        }}
                      >
                        {product.name}
                      </h3>
                      {typeof brand === "string" && (
                        <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 6 }}>
                          by {brand}
                        </div>
                      )}
                      <p
                        style={{
                          fontSize: 13,
                          color: "var(--text-muted)",
                          margin: "0 0 10px",
                        }}
                      >
                        {product.description}
                      </p>
                    </div>
                  </div>

                  <div
                    style={{
                      padding: "12px 16px 16px",
                      borderTop: "1px solid var(--border)",
                    }}
                  >
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        marginBottom: 10,
                      }}
                    >
                      <strong style={{ fontSize: 19 }}>
                        {formatCents(product.price_cents, product.currency)}
                      </strong>
                      <span
                        className={`badge ${product.in_stock ? "badge-green" : "badge-red"}`}
                      >
                        {product.in_stock ? "In Stock" : "Out of Stock"}
                      </span>
                    </div>

                    <div style={{ display: "flex", gap: 8 }}>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        style={{ flex: 1 }}
                        disabled={!product.in_stock || busy}
                        onClick={() => void handleAddToCart(product, 1, false)}
                      >
                        <ShoppingBag size={14} />
                        {product.in_stock ? "Add to Bag" : "Unavailable"}
                      </button>
                      {product.in_stock && (
                        <button
                          type="button"
                          className="btn btn-success btn-sm"
                          disabled={busy}
                          onClick={() => void handleAddToCart(product, 1, true)}
                        >
                          Buy Now
                        </button>
                      )}
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => {
                          setDetailQty(1);
                          setSelectedProduct(product);
                        }}
                      >
                        Details
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </main>

      <footer className="footer">
        <div className="footer-inner">
          <div>
            <strong>Velora Commerce</strong> · Secure payments, fast dispatch, easy returns.
          </div>
          <div style={{ display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap" }}>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
              <ShieldCheck size={14} /> Buyer Protection
            </span>
            <button type="button" className="link-btn" onClick={onOpenPolicy}>
              Cancellation &amp; Refunds
            </button>
            <button
              type="button"
              style={{
                background: "none",
                border: "none",
                color: "var(--text-muted)",
                cursor: "pointer",
                fontSize: 13,
                padding: 0,
              }}
              onClick={onOpenAdmin}
            >
              Store Admin
            </button>
          </div>
        </div>
      </footer>

      {/* Consumer Product Detail Modal */}
      {selectedProduct && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(15, 23, 42, 0.5)",
            display: "grid",
            placeItems: "center",
            padding: 20,
            zIndex: 50,
          }}
          onClick={() => setSelectedProduct(null)}
        >
          <div
            className="card"
            style={{ maxWidth: 620, width: "100%", maxHeight: "88vh", overflowY: "auto" }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <span className="badge badge-blue" style={{ textTransform: "capitalize" }}>
                {selectedProduct.category}
              </span>
              <button type="button" className="btn btn-sm" onClick={() => setSelectedProduct(null)}>
                <X size={15} />
              </button>
            </div>

            {selectedProduct.image_url && (
              <img
                src={selectedProduct.image_url}
                alt={selectedProduct.name}
                style={{ width: "100%", maxHeight: 240, objectFit: "cover", borderRadius: 10, marginBottom: 14 }}
              />
            )}

            <h2 style={{ margin: "0 0 6px", fontSize: 22 }}>{selectedProduct.name}</h2>
            <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 12 }}>
              <strong style={{ fontSize: 24 }}>
                {formatCents(selectedProduct.price_cents, selectedProduct.currency)}
              </strong>
              <span className={`badge ${selectedProduct.in_stock ? "badge-green" : "badge-red"}`}>
                {selectedProduct.in_stock
                  ? `${selectedProduct.available_quantity} in stock`
                  : "Out of stock"}
              </span>
            </div>

            <p style={{ margin: "0 0 16px", fontSize: 14, color: "var(--text-muted)" }}>
              {selectedProduct.description}
            </p>

            {Object.keys(selectedProduct.attributes || {}).length > 0 && (
              <div style={{ marginBottom: 18 }}>
                <h4 style={{ margin: "0 0 8px", fontSize: 14 }}>Specifications</h4>
                <div className="table-wrap">
                  <table>
                    <tbody>
                      {Object.entries(selectedProduct.attributes).map(([k, v]) => (
                        <tr key={k}>
                          <td style={{ fontWeight: 600, textTransform: "capitalize", width: "36%" }}>
                            {k.replace(/_/g, " ")}
                          </td>
                          <td>{Array.isArray(v) ? v.join(", ") : String(v)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
              <label style={{ fontSize: 13, fontWeight: 600 }}>Qty:</label>
              <input
                type="number"
                min={1}
                max={Math.max(1, selectedProduct.available_quantity)}
                className="input"
                style={{ width: 80 }}
                value={detailQty}
                onChange={(e) => setDetailQty(Math.max(1, Number(e.target.value) || 1))}
              />
              <button
                type="button"
                className="btn btn-primary"
                style={{ flex: 1 }}
                disabled={!selectedProduct.in_stock || busy}
                onClick={() => {
                  const prod = selectedProduct;
                  setSelectedProduct(null);
                  void handleAddToCart(prod, detailQty);
                }}
              >
                <ShoppingBag size={16} /> Add to Bag
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Customer Auth Modal */}
      {showAuthModal && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(15, 23, 42, 0.5)",
            display: "grid",
            placeItems: "center",
            padding: 20,
            zIndex: 55,
          }}
          onClick={() => setShowAuthModal(false)}
        >
          <div className="card" style={{ maxWidth: 420, width: "100%" }} onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h3 style={{ margin: 0 }}>
                {authMode === "login" ? "Sign In to Velora" : "Create Velora Account"}
              </h3>
              <button type="button" className="btn btn-sm" onClick={() => setShowAuthModal(false)}>
                <X size={15} />
              </button>
            </div>

            <form className="grid" style={{ gap: 12 }} onSubmit={(e) => void handleAuthSubmit(e)}>
              {authMode === "register" && (
                <div>
                  <label style={{ fontSize: 12, fontWeight: 600 }}>Full Name</label>
                  <input
                    className="input"
                    value={authName}
                    onChange={(e) => setAuthName(e.target.value)}
                    required
                  />
                </div>
              )}
              <div>
                <label style={{ fontSize: 12, fontWeight: 600 }}>Email</label>
                <input
                  type="email"
                  className="input"
                  value={authEmail}
                  onChange={(e) => setAuthEmail(e.target.value)}
                  required
                />
              </div>
              <div>
                <label style={{ fontSize: 12, fontWeight: 600 }}>Password</label>
                <input
                  type="password"
                  className="input"
                  minLength={6}
                  value={authPassword}
                  onChange={(e) => setAuthPassword(e.target.value)}
                  required
                />
              </div>
              <button type="submit" className="btn btn-primary" disabled={busy}>
                {authMode === "login" ? "Sign In" : "Create Account"}
              </button>
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => void handleQuickGuestAccount()}
              >
                Continue with Demo Customer Account
              </button>
            </form>

            <div style={{ marginTop: 12, fontSize: 13, textAlign: "center" }}>
              {authMode === "login" ? (
                <button
                  type="button"
                  style={{ background: "none", border: "none", color: "var(--primary)", cursor: "pointer" }}
                  onClick={() => setAuthMode("register")}
                >
                  New to Velora? Create an account
                </button>
              ) : (
                <button
                  type="button"
                  style={{ background: "none", border: "none", color: "var(--primary)", cursor: "pointer" }}
                  onClick={() => setAuthMode("login")}
                >
                  Already have an account? Sign in
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Shopping Bag & Checkout Drawer */}
      {showCartDrawer && cart && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(15, 23, 42, 0.5)",
            display: "flex",
            justifyContent: "flex-end",
            zIndex: 60,
          }}
          onClick={() => setShowCartDrawer(false)}
        >
          <div
            style={{
              width: "100%",
              maxWidth: 460,
              background: "var(--surface)",
              height: "100%",
              overflowY: "auto",
              padding: 24,
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
              <h3 style={{ margin: 0, display: "flex", alignItems: "center", gap: 8 }}>
                <ShoppingCart size={18} /> Shopping Bag
              </h3>
              <button type="button" className="btn btn-sm" onClick={() => setShowCartDrawer(false)}>
                <X size={15} />
              </button>
            </div>

            {cart.items.length === 0 ? (
              <p style={{ color: "var(--text-muted)" }}>Your shopping bag is empty.</p>
            ) : (
              <>
                <div className="grid" style={{ gap: 10, marginBottom: 16 }}>
                  {cart.items.map((item) => (
                    <div
                      key={item.id}
                      style={{
                        border: "1px solid var(--border)",
                        borderRadius: 10,
                        padding: 12,
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: 10,
                      }}
                    >
                      <div>
                        <div style={{ fontWeight: 600, fontSize: 14 }}>{item.product_name}</div>
                        <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                          {formatCents(item.unit_price_cents)} each
                        </div>
                      </div>
                      <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                        <button
                          type="button"
                          className="btn btn-sm"
                          disabled={busy}
                          onClick={() => void handleUpdateQty(item.id, item.quantity - 1)}
                        >
                          -
                        </button>
                        <span style={{ minWidth: 20, textAlign: "center", fontWeight: 600 }}>
                          {item.quantity}
                        </span>
                        <button
                          type="button"
                          className="btn btn-sm"
                          disabled={busy}
                          onClick={() => void handleUpdateQty(item.id, item.quantity + 1)}
                        >
                          +
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          disabled={busy}
                          onClick={() => void handleUpdateQty(item.id, 0)}
                          title="Remove"
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>

                <div
                  style={{
                    background: "var(--surface-subtle)",
                    borderRadius: 10,
                    padding: 12,
                    marginBottom: 16,
                    fontSize: 14,
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span>Subtotal</span>
                    <span>{formatCents(cart.pricing.subtotal_cents)}</span>
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span>Estimated Tax (8%)</span>
                    <span>{formatCents(cart.pricing.tax_cents)}</span>
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span>Shipping</span>
                    <span>
                      {cart.pricing.shipping_cents === 0
                        ? "Free"
                        : formatCents(cart.pricing.shipping_cents)}
                    </span>
                  </div>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      fontWeight: 700,
                      fontSize: 16,
                      borderTop: "1px solid var(--border)",
                      marginTop: 8,
                      paddingTop: 8,
                    }}
                  >
                    <span>Order Total</span>
                    <span>{formatCents(cart.pricing.total_cents)}</span>
                  </div>
                </div>

                <button
                  type="button"
                  className="btn btn-primary"
                  style={{ width: "100%", padding: "12px 16px", fontSize: 15 }}
                  onClick={() => {
                    setShowCartDrawer(false);
                    onOpenCheckout();
                  }}
                >
                  <CreditCard size={16} />
                  Proceed to Checkout ({formatCents(cart.pricing.total_cents)}) →
                </button>
                <p style={{ margin: "12px 0 0", fontSize: 12, color: "var(--text-muted)", textAlign: "center" }}>
                  Paid orders can be cancelled with a refund request. The store issues the refund.{" "}
                  <button
                    type="button"
                    className="link-btn"
                    onClick={() => {
                      setShowCartDrawer(false);
                      onOpenPolicy();
                    }}
                  >
                    Cancellation &amp; Refund Policy
                  </button>
                </p>
              </>
            )}
          </div>
        </div>
      )}

      {/* Customer Orders Modal */}
      {showOrdersModal && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(15, 23, 42, 0.5)",
            display: "grid",
            placeItems: "center",
            padding: 20,
            zIndex: 60,
          }}
          onClick={() => setShowOrdersModal(false)}
        >
          <div
            className="card"
            style={{ maxWidth: 720, width: "100%", maxHeight: "85vh", overflowY: "auto" }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h3 style={{ margin: 0, display: "flex", alignItems: "center", gap: 8 }}>
                <CheckCircle2 size={18} color="#15803d" /> Your Orders
              </h3>
              <button type="button" className="btn btn-sm" onClick={() => setShowOrdersModal(false)}>
                <X size={15} />
              </button>
            </div>
            {orders.length === 0 ? (
              <p style={{ color: "var(--text-muted)", margin: 0 }}>
                You haven&apos;t placed any orders yet.
              </p>
            ) : (
              <div className="grid" style={{ gap: 10 }}>
                {orders.map((ord) => {
                  const canRequestRefund =
                    ord.payment_status === "paid" &&
                    ord.refund_status !== "requested" &&
                    ord.refund_status !== "completed" &&
                    ord.status !== "cancelled" &&
                    ord.status !== "failed";
                  return (
                    <div
                      key={ord.id}
                      style={{ border: "1px solid var(--border)", borderRadius: 10, padding: 12 }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
                        <div>
                          <div className="mono" style={{ fontWeight: 700 }}>{ord.order_number}</div>
                          <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                            {formatDateTime(ord.created_at)}
                          </div>
                        </div>
                        <strong>{formatCents(ord.total_cents, ord.currency)}</strong>
                      </div>
                      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "8px 0" }}>
                        <span className={`badge ${ord.status === "confirmed" ? "badge-green" : "badge-slate"}`}>
                          {ord.status}
                        </span>
                        <span
                          className={`badge ${
                            ord.payment_status === "paid"
                              ? "badge-green"
                              : ord.payment_status === "refunded"
                                ? "badge-amber"
                                : "badge-slate"
                          }`}
                        >
                          {ord.payment_status}
                        </span>
                        {ord.refund_status === "requested" && (
                          <span className="badge badge-amber">Refund requested</span>
                        )}
                      </div>
                      <div style={{ fontSize: 13, color: "var(--text-muted)" }}>
                        {ord.items.map((i) => `${i.quantity}x ${i.product_name}`).join(", ")}
                      </div>
                      {ord.refund_status === "requested" && (
                        <p style={{ margin: "8px 0 0", fontSize: 13 }}>
                          Waiting for the store to issue this refund
                          {ord.refund_reason ? `: ${ord.refund_reason}` : "."}
                        </p>
                      )}
                      {canRequestRefund && refundOrderId !== ord.id && (
                        <button
                          type="button"
                          className="btn btn-sm"
                          style={{ marginTop: 10 }}
                          disabled={busy}
                          onClick={() => {
                            setRefundOrderId(ord.id);
                            setRefundReason("");
                          }}
                        >
                          Cancel &amp; request refund
                        </button>
                      )}
                      {canRequestRefund && refundOrderId === ord.id && (
                        <div style={{ marginTop: 10, display: "grid", gap: 8 }}>
                          <textarea
                            className="input"
                            rows={2}
                            maxLength={300}
                            placeholder="Reason (optional)"
                            value={refundReason}
                            onChange={(e) => setRefundReason(e.target.value)}
                          />
                          <div style={{ display: "flex", gap: 8 }}>
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              disabled={busy}
                              onClick={() => void handleRequestRefund(ord.id)}
                            >
                              Submit request
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm"
                              disabled={busy}
                              onClick={() => setRefundOrderId(null)}
                            >
                              Keep order
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
            <p style={{ margin: "14px 0 0", fontSize: 13, color: "var(--text-muted)" }}>
              Cancel a paid order here. The store sees the request and issues the refund.{" "}
              <button
                type="button"
                className="link-btn"
                onClick={() => {
                  setShowOrdersModal(false);
                  onOpenPolicy();
                }}
              >
                Read the Cancellation &amp; Refund Policy
              </button>
            </p>
          </div>
        </div>
      )}
    </>
  );
}

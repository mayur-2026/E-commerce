import { useEffect, useState } from "react";
import {
  ArrowLeft,
  CreditCard,
  Database,
  LayoutDashboard,
  LogOut,
  Package,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  ShoppingBag,
  Trash2,
  UserPlus,
  Users,
} from "lucide-react";
import { api } from "../api/client";
import type {
  AdminCustomerSummary,
  AdminUserPublic,
  OrderPublic,
  ProductPublic,
} from "../types/api";
import { formatCents, formatDateTime } from "../utils/format";

interface AdminConsoleViewProps {
  onBackToStore: () => void;
}

type AdminTab = "overview" | "products" | "users" | "orders";

const ADMIN_TOKEN_KEY = "velora_admin_token";

export function AdminConsoleView({ onBackToStore }: AdminConsoleViewProps) {
  const [token, setToken] = useState<string>(() => localStorage.getItem(ADMIN_TOKEN_KEY) || "");
  const [adminUser, setAdminUser] = useState<AdminUserPublic | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "signup">("login");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [signupCode, setSignupCode] = useState("");

  const [activeTab, setActiveTab] = useState<AdminTab>("overview");
  const [products, setProducts] = useState<ProductPublic[]>([]);
  const [customers, setCustomers] = useState<AdminCustomerSummary[]>([]);
  const [orders, setOrders] = useState<OrderPublic[]>([]);

  // New Product Form
  const [newSku, setNewSku] = useState("");
  const [newProdName, setNewProdName] = useState("");
  const [newCategory, setNewCategory] = useState("electronics");
  const [newPriceDollars, setNewPriceDollars] = useState("49.99");
  const [newStockQty, setNewStockQty] = useState("20");
  const [newDescription, setNewDescription] = useState("");

  // New Customer Form
  const [newUserName, setNewUserName] = useState("");
  const [newUserEmail, setNewUserEmail] = useState("");
  const [newUserPhone, setNewUserPhone] = useState("");
  const [newUserPassword, setNewUserPassword] = useState("");

  // Orders Filter
  const [orderStatusFilter, setOrderStatusFilter] = useState("");
  const [paymentFilter, setPaymentFilter] = useState("");
  const [refundFilter, setRefundFilter] = useState("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadDashboard = async (activeToken: string) => {
    if (!activeToken) {
      setAdminUser(null);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const [me, prodRes, custRows, orderRes] = await Promise.all([
        api.adminMe(activeToken),
        api.adminListProducts(activeToken),
        api.adminListCustomers(activeToken),
        api.adminListOrders(activeToken),
      ]);
      setAdminUser(me);
      setProducts(prodRes.items);
      setCustomers(custRows);
      setOrders(orderRes.items);
    } catch (err) {
      localStorage.removeItem(ADMIN_TOKEN_KEY);
      setToken("");
      setAdminUser(null);
      setError(err instanceof Error ? err.message : "Session expired. Please sign in again.");
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (token) {
      void loadDashboard(token);
    }
  }, [token]);

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res =
        authMode === "signup"
          ? await api.adminSignup({
              email,
              full_name: fullName,
              password,
              signup_code: signupCode.trim() || undefined,
            })
          : await api.adminLogin({
              email,
              password,
            });
      localStorage.setItem(ADMIN_TOKEN_KEY, res.access_token);
      setToken(res.access_token);
      setAdminUser(res.admin);
      setNotice(`Signed in as ${res.admin.full_name}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleLogout = () => {
    localStorage.removeItem(ADMIN_TOKEN_KEY);
    setToken("");
    setAdminUser(null);
    setProducts([]);
    setCustomers([]);
    setOrders([]);
  };

  const handleAddProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const priceCents = Math.round(Number(newPriceDollars) * 100);
      const stock = Math.max(0, Math.round(Number(newStockQty) || 0));
      const created = await api.adminCreateProduct(token, {
        sku: newSku.trim().toUpperCase(),
        name: newProdName.trim(),
        category: newCategory.trim().toLowerCase(),
        price_cents: priceCents,
        stock_quantity: stock,
        description: newDescription.trim(),
      });
      setNewSku("");
      setNewProdName("");
      setNewDescription("");
      setNotice(`Added product "${created.name}" (${created.sku}).`);
      await loadDashboard(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create product.");
    } finally {
      setBusy(false);
    }
  };

  const handleRestock = async (product: ProductPublic, delta: number) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const nextQty = Math.max(0, product.stock_quantity + delta);
      await api.adminUpdateInventory(token, product.id, nextQty);
      setNotice(`Updated stock for ${product.sku} to ${nextQty}.`);
      await loadDashboard(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update inventory.");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleProductActive = async (product: ProductPublic) => {
    setBusy(true);
    setError(null);
    try {
      await api.adminUpdateProduct(token, product.id, { is_active: !product.is_active });
      await loadDashboard(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update product status.");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteProduct = async (product: ProductPublic) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.adminDeleteProduct(token, product.id);
      setNotice(res.message);
      await loadDashboard(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove product.");
    } finally {
      setBusy(false);
    }
  };

  const handleSeedCatalog = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.adminSeedCatalog(token);
      setNotice(`Catalog seeded: ${res.created} added, ${res.skipped} already existed.`);
      await loadDashboard(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to seed catalog.");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await api.adminCreateCustomer(token, {
        full_name: newUserName.trim(),
        email: newUserEmail.trim(),
        phone: newUserPhone.trim() || undefined,
        password: newUserPassword,
      });
      setNewUserName("");
      setNewUserEmail("");
      setNewUserPhone("");
      setNewUserPassword("");
      setNotice(`Created user account for ${created.email}.`);
      await loadDashboard(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create customer.");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleCustomerActive = async (customer: AdminCustomerSummary) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api.adminUpdateCustomer(token, customer.id, { is_active: !customer.is_active });
      setNotice(
        `${customer.email} is now ${!customer.is_active ? "active" : "suspended"}.`,
      );
      await loadDashboard(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user.");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteCustomer = async (customer: AdminCustomerSummary) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.adminDeleteCustomer(token, customer.id);
      setNotice(res.message);
      await loadDashboard(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not remove customer.");
    } finally {
      setBusy(false);
    }
  };

  const handleOrderStatusChange = async (orderId: string, nextStatus: string) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await api.adminUpdateOrder(token, orderId, { status: nextStatus });
      setNotice(`Order ${updated.order_number} updated to "${updated.status}".`);
      await loadDashboard(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update order.");
    } finally {
      setBusy(false);
    }
  };

  const handleRefundOrder = async (order: OrderPublic) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await api.adminRefundOrder(
        token,
        order.id,
        order.refund_reason || "Refund issued from Velora Store Admin",
      );
      setNotice(
        order.refund_status === "requested"
          ? `Issued the refund for ${updated.order_number}.`
          : `Refunded order ${updated.order_number} and restored inventory.`,
      );
      await loadDashboard(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Refund failed.");
    } finally {
      setBusy(false);
    }
  };

  const totalRevenueCents = orders
    .filter((o) => o.payment_status === "paid")
    .reduce((sum, o) => sum + o.total_cents, 0);

  const refundRequestCount = orders.filter((o) => o.refund_status === "requested").length;

  const filteredOrders = orders
    .filter((o) => {
      if (orderStatusFilter && o.status !== orderStatusFilter) return false;
      if (paymentFilter && o.payment_status !== paymentFilter) return false;
      if (refundFilter === "requested" && o.refund_status !== "requested") return false;
      return true;
    })
    .slice()
    .sort((a, b) => {
      const rank = (order: OrderPublic) => (order.refund_status === "requested" ? 0 : 1);
      return rank(a) - rank(b);
    });

  // -------------------------------------------------------------------------
  // Unauthenticated View: Admin Login & Signup Page
  // -------------------------------------------------------------------------
  if (!adminUser) {
    return (
      <>
        <header className="topbar">
          <div className="topbar-inner">
            <div className="brand">
              <div className="brand-icon" style={{ background: "#0f172a" }}>
                <ShoppingBag size={20} />
              </div>
              <div>
                <div className="brand-title">Velora Admin Portal</div>
                <div className="brand-sub">Store Management · Products · Users · Payments</div>
              </div>
            </div>
            <button type="button" className="btn btn-sm" onClick={onBackToStore}>
              <ArrowLeft size={15} /> Back to Storefront
            </button>
          </div>
        </header>

        <main
          className="main-container"
          style={{ display: "grid", placeItems: "center", paddingTop: 48 }}
        >
          <div className="card" style={{ maxWidth: 440, width: "100%", padding: 28 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 8 }}>
              <ShieldCheck size={22} color="#2563eb" />
              <h2 style={{ margin: 0, fontSize: 20 }}>
                {authMode === "login" ? "Admin Sign In" : "Create Admin Account"}
              </h2>
            </div>
            <p style={{ margin: "0 0 18px", fontSize: 14, color: "var(--text-muted)" }}>
              {authMode === "login"
                ? "Sign in to manage products, inventory, customer accounts, orders, and payments."
                : "Register a store administrator account for Velora."}
            </p>

            <div style={{ display: "flex", gap: 8, marginBottom: 18 }}>
              <button
                type="button"
                className={`btn btn-sm ${authMode === "login" ? "btn-primary" : ""}`}
                style={{ flex: 1 }}
                onClick={() => {
                  setAuthMode("login");
                  setError(null);
                }}
              >
                Sign In
              </button>
              <button
                type="button"
                className={`btn btn-sm ${authMode === "signup" ? "btn-primary" : ""}`}
                style={{ flex: 1 }}
                onClick={() => {
                  setAuthMode("signup");
                  setError(null);
                }}
              >
                Sign Up
              </button>
            </div>

            {error && <div className="alert alert-error">{error}</div>}
            {notice && <div className="alert alert-success">{notice}</div>}

            <form className="grid" style={{ gap: 12 }} onSubmit={(e) => void handleAuthSubmit(e)}>
              {authMode === "signup" && (
                <div>
                  <label style={{ fontSize: 12, fontWeight: 600 }}>Full Name</label>
                  <input
                    className="input"
                    placeholder="Store Manager Name"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    required
                  />
                </div>
              )}
              <div>
                <label style={{ fontSize: 12, fontWeight: 600 }}>Admin Email</label>
                <input
                  type="email"
                  className="input"
                  placeholder="admin@velora.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </div>
              <div>
                <label style={{ fontSize: 12, fontWeight: 600 }}>Password</label>
                <input
                  type="password"
                  className="input"
                  minLength={6}
                  placeholder="••••••••"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </div>
              {authMode === "signup" && (
                <div>
                  <label style={{ fontSize: 12, fontWeight: 600 }}>
                    Invite Code (required in production if configured)
                  </label>
                  <input
                    type="password"
                    className="input"
                    placeholder="Optional in local dev"
                    value={signupCode}
                    onChange={(e) => setSignupCode(e.target.value)}
                  />
                </div>
              )}
              <button type="submit" className="btn btn-primary" disabled={busy}>
                {authMode === "login" ? "Sign In to Admin Portal" : "Create Admin Account"}
              </button>
            </form>
          </div>
        </main>
      </>
    );
  }

  // -------------------------------------------------------------------------
  // Authenticated View: Standard Store Admin Dashboard
  // -------------------------------------------------------------------------
  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <div className="brand-icon" style={{ background: "#0f172a" }}>
              <ShoppingBag size={20} />
            </div>
            <div>
              <div className="brand-title">Velora Admin Portal</div>
              <div className="brand-sub">Signed in as {adminUser.full_name} ({adminUser.email})</div>
            </div>
          </div>

          <nav className="nav-tabs">
            <button
              type="button"
              className={`nav-tab ${activeTab === "overview" ? "active" : ""}`}
              onClick={() => setActiveTab("overview")}
            >
              <LayoutDashboard size={15} /> Overview
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === "products" ? "active" : ""}`}
              onClick={() => setActiveTab("products")}
            >
              <Package size={15} /> Products ({products.length})
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === "users" ? "active" : ""}`}
              onClick={() => setActiveTab("users")}
            >
              <Users size={15} /> Users ({customers.length})
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === "orders" ? "active" : ""}`}
              onClick={() => setActiveTab("orders")}
            >
              <CreditCard size={15} /> Orders &amp; Payments ({orders.length})
              {refundRequestCount > 0 && (
                <span className="badge badge-amber">{refundRequestCount} refund</span>
              )}
            </button>
          </nav>

          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <button
              type="button"
              className="btn btn-sm"
              disabled={busy}
              onClick={() => void loadDashboard(token)}
            >
              <RefreshCw size={14} /> Refresh
            </button>
            <button type="button" className="btn btn-sm" onClick={onBackToStore}>
              <ArrowLeft size={14} /> Storefront
            </button>
            <button type="button" className="btn btn-sm" onClick={handleLogout} title="Sign Out">
              <LogOut size={14} />
            </button>
          </div>
        </div>
      </header>

      <main className="main-container">
        {error && <div className="alert alert-error">{error}</div>}
        {notice && <div className="alert alert-success">{notice}</div>}
        {refundRequestCount > 0 && activeTab !== "orders" && (
          <div className="alert alert-info" style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
            <span>
              {refundRequestCount} refund {refundRequestCount === 1 ? "request is" : "requests are"} waiting for you to issue.
            </span>
            <button type="button" className="btn btn-sm" onClick={() => setActiveTab("orders")}>
              Review requests
            </button>
          </div>
        )}

        {/* OVERVIEW TAB */}
        {activeTab === "overview" && (
          <div className="grid" style={{ gap: 20 }}>
            <div className="grid grid-4">
              <div className="card">
                <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Paid Revenue</div>
                <div style={{ fontSize: 24, fontWeight: 700, marginTop: 6 }}>
                  {formatCents(totalRevenueCents)}
                </div>
              </div>
              <div className="card">
                <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Total Orders</div>
                <div style={{ fontSize: 24, fontWeight: 700, marginTop: 6 }}>{orders.length}</div>
              </div>
              <div className="card">
                <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Catalog Products</div>
                <div style={{ fontSize: 24, fontWeight: 700, marginTop: 6 }}>{products.length}</div>
              </div>
              <div className="card">
                <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Registered Users</div>
                <div style={{ fontSize: 24, fontWeight: 700, marginTop: 6 }}>{customers.length}</div>
              </div>
            </div>

            <div className="grid grid-2">
              <div className="card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
                  <h3 style={{ margin: 0, fontSize: 16 }}>Recent Orders &amp; Payments</h3>
                  <button type="button" className="btn btn-sm" onClick={() => setActiveTab("orders")}>
                    Manage All →
                  </button>
                </div>
                {orders.length === 0 ? (
                  <p style={{ margin: 0, color: "var(--text-muted)", fontSize: 14 }}>
                    No orders placed yet.
                  </p>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Order #</th>
                          <th>Status</th>
                          <th>Payment</th>
                          <th>Total</th>
                        </tr>
                      </thead>
                      <tbody>
                        {orders.slice(0, 6).map((o) => (
                          <tr key={o.id}>
                            <td className="mono">{o.order_number}</td>
                            <td>
                              <span
                                className={`badge ${
                                  o.status === "confirmed" || o.status === "delivered"
                                    ? "badge-green"
                                    : o.status === "cancelled" || o.status === "failed"
                                      ? "badge-red"
                                      : "badge-amber"
                                }`}
                              >
                                {o.status}
                              </span>
                            </td>
                            <td>{o.payment_status}</td>
                            <td>{formatCents(o.total_cents, o.currency)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              <div className="card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
                  <h3 style={{ margin: 0, fontSize: 16 }}>Low / Out-of-Stock Inventory</h3>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={busy}
                    onClick={() => void handleSeedCatalog()}
                  >
                    <Database size={14} /> Seed Sample Catalog
                  </button>
                </div>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>SKU</th>
                        <th>Product</th>
                        <th>Available</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {[...products]
                        .sort((a, b) => a.available_quantity - b.available_quantity)
                        .slice(0, 6)
                        .map((p) => (
                          <tr key={p.id}>
                            <td className="mono">{p.sku}</td>
                            <td>{p.name}</td>
                            <td>
                              <span className={`badge ${p.available_quantity > 5 ? "badge-green" : "badge-red"}`}>
                                {p.available_quantity}
                              </span>
                            </td>
                            <td>
                              <button
                                type="button"
                                className="btn btn-sm"
                                disabled={busy}
                                onClick={() => void handleRestock(p, 10)}
                              >
                                +10
                              </button>
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* PRODUCTS TAB */}
        {activeTab === "products" && (
          <div className="grid" style={{ gap: 20 }}>
            <form className="card" onSubmit={(e) => void handleAddProduct(e)}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
                <h3 style={{ margin: 0, fontSize: 16, display: "flex", alignItems: "center", gap: 8 }}>
                  <Plus size={18} color="#2563eb" /> Add New Product
                </h3>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={busy}
                  onClick={() => void handleSeedCatalog()}
                >
                  <Database size={14} /> Seed Sample Catalog
                </button>
              </div>

              <div className="grid grid-4" style={{ gap: 12, marginBottom: 12 }}>
                <div>
                  <label style={{ fontSize: 12, fontWeight: 600 }}>SKU</label>
                  <input
                    className="input mono"
                    placeholder="ELEC-MON-012"
                    value={newSku}
                    onChange={(e) => setNewSku(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <label style={{ fontSize: 12, fontWeight: 600 }}>Product Name</label>
                  <input
                    className="input"
                    placeholder="Dell UltraSharp 27 Monitor"
                    value={newProdName}
                    onChange={(e) => setNewProdName(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <label style={{ fontSize: 12, fontWeight: 600 }}>Category</label>
                  <input
                    className="input"
                    placeholder="electronics"
                    value={newCategory}
                    onChange={(e) => setNewCategory(e.target.value)}
                    required
                  />
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                  <div>
                    <label style={{ fontSize: 12, fontWeight: 600 }}>Price (USD)</label>
                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      className="input"
                      value={newPriceDollars}
                      onChange={(e) => setNewPriceDollars(e.target.value)}
                      required
                    />
                  </div>
                  <div>
                    <label style={{ fontSize: 12, fontWeight: 600 }}>Stock</label>
                    <input
                      type="number"
                      min="0"
                      className="input"
                      value={newStockQty}
                      onChange={(e) => setNewStockQty(e.target.value)}
                      required
                    />
                  </div>
                </div>
              </div>
              <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
                <input
                  className="input"
                  style={{ flex: 1 }}
                  placeholder="Product description & key highlights..."
                  value={newDescription}
                  onChange={(e) => setNewDescription(e.target.value)}
                />
                <button type="submit" className="btn btn-primary" disabled={busy}>
                  <Plus size={15} /> Create Product
                </button>
              </div>
            </form>

            <div className="card">
              <h3 style={{ margin: "0 0 12px", fontSize: 16 }}>
                Catalog &amp; Inventory ({products.length})
              </h3>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>SKU</th>
                      <th>Name</th>
                      <th>Category</th>
                      <th>Price</th>
                      <th>Stock</th>
                      <th>Status</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {products.map((p) => (
                      <tr key={p.id}>
                        <td className="mono">{p.sku}</td>
                        <td style={{ fontWeight: 600 }}>{p.name}</td>
                        <td style={{ textTransform: "capitalize" }}>{p.category}</td>
                        <td>{formatCents(p.price_cents, p.currency)}</td>
                        <td>
                          {p.available_quantity} avail ({p.stock_quantity} total)
                        </td>
                        <td>
                          <span className={`badge ${p.is_active ? "badge-green" : "badge-slate"}`}>
                            {p.is_active ? "Active" : "Archived"}
                          </span>
                        </td>
                        <td>
                          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                            <button
                              type="button"
                              className="btn btn-sm"
                              disabled={busy}
                              onClick={() => void handleRestock(p, 10)}
                            >
                              +10 Stock
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm"
                              disabled={busy}
                              onClick={() => void handleToggleProductActive(p)}
                            >
                              {p.is_active ? "Archive" : "Activate"}
                            </button>
                            <button
                              type="button"
                              className="btn btn-danger btn-sm"
                              disabled={busy}
                              onClick={() => void handleDeleteProduct(p)}
                              title="Delete or archive product"
                            >
                              <Trash2 size={13} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* USERS TAB */}
        {activeTab === "users" && (
          <div className="grid" style={{ gap: 20 }}>
            <form className="card" onSubmit={(e) => void handleCreateCustomer(e)}>
              <h3 style={{ margin: "0 0 12px", fontSize: 16, display: "flex", alignItems: "center", gap: 8 }}>
                <UserPlus size={18} color="#2563eb" /> Add New Customer
              </h3>
              <div className="grid grid-4" style={{ gap: 12 }}>
                <input
                  className="input"
                  placeholder="Full Name"
                  value={newUserName}
                  onChange={(e) => setNewUserName(e.target.value)}
                  required
                />
                <input
                  type="email"
                  className="input"
                  placeholder="Email Address"
                  value={newUserEmail}
                  onChange={(e) => setNewUserEmail(e.target.value)}
                  required
                />
                <input
                  className="input"
                  placeholder="Phone (optional)"
                  value={newUserPhone}
                  onChange={(e) => setNewUserPhone(e.target.value)}
                />
                <div style={{ display: "flex", gap: 8 }}>
                  <input
                    type="password"
                    className="input"
                    minLength={6}
                    placeholder="Password (min 6)"
                    value={newUserPassword}
                    onChange={(e) => setNewUserPassword(e.target.value)}
                    required
                  />
                  <button type="submit" className="btn btn-primary" disabled={busy}>
                    Add
                  </button>
                </div>
              </div>
            </form>

            <div className="card">
              <h3 style={{ margin: "0 0 12px", fontSize: 16 }}>
                Customer Accounts ({customers.length})
              </h3>
              {customers.length === 0 ? (
                <p style={{ margin: 0, color: "var(--text-muted)", fontSize: 14 }}>
                  No customers registered yet.
                </p>
              ) : (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Email</th>
                        <th>Phone</th>
                        <th>Orders</th>
                        <th>Total Spent</th>
                        <th>Status</th>
                        <th>Joined</th>
                        <th>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {customers.map((c) => (
                        <tr key={c.id}>
                          <td style={{ fontWeight: 600 }}>{c.full_name}</td>
                          <td className="mono" style={{ fontSize: 12 }}>{c.email}</td>
                          <td>{c.phone || "—"}</td>
                          <td>{c.order_count}</td>
                          <td>{formatCents(c.total_spent_cents)}</td>
                          <td>
                            <span className={`badge ${c.is_active ? "badge-green" : "badge-red"}`}>
                              {c.is_active ? "Active" : "Suspended"}
                            </span>
                          </td>
                          <td style={{ fontSize: 12 }}>{formatDateTime(c.created_at)}</td>
                          <td>
                            <div style={{ display: "flex", gap: 6 }}>
                              <button
                                type="button"
                                className="btn btn-sm"
                                disabled={busy}
                                onClick={() => void handleToggleCustomerActive(c)}
                              >
                                {c.is_active ? "Suspend" : "Activate"}
                              </button>
                              <button
                                type="button"
                                className="btn btn-danger btn-sm"
                                disabled={busy}
                                onClick={() => void handleDeleteCustomer(c)}
                                title="Remove customer"
                              >
                                <Trash2 size={13} />
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* ORDERS & PAYMENTS TAB */}
        {activeTab === "orders" && (
          <div className="card">
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                flexWrap: "wrap",
                gap: 12,
                marginBottom: 14,
              }}
            >
              <h3 style={{ margin: 0, fontSize: 16 }}>
                Orders &amp; Payment Transactions ({filteredOrders.length})
              </h3>
              <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                <select
                  className="select"
                  style={{ width: 180 }}
                  value={refundFilter}
                  onChange={(e) => setRefundFilter(e.target.value)}
                >
                  <option value="">All refund requests</option>
                  <option value="requested">Waiting to issue ({refundRequestCount})</option>
                </select>
                <select
                  className="select"
                  style={{ width: 170 }}
                  value={orderStatusFilter}
                  onChange={(e) => setOrderStatusFilter(e.target.value)}
                >
                  <option value="">All Order Statuses</option>
                  <option value="confirmed">confirmed</option>
                  <option value="processing">processing</option>
                  <option value="shipped">shipped</option>
                  <option value="delivered">delivered</option>
                  <option value="cancelled">cancelled</option>
                  <option value="failed">failed</option>
                </select>
                <select
                  className="select"
                  style={{ width: 170 }}
                  value={paymentFilter}
                  onChange={(e) => setPaymentFilter(e.target.value)}
                >
                  <option value="">All Payment Statuses</option>
                  <option value="paid">paid</option>
                  <option value="unpaid">unpaid</option>
                  <option value="refunded">refunded</option>
                  <option value="failed">failed</option>
                </select>
              </div>
            </div>

            {filteredOrders.length === 0 ? (
              <p style={{ margin: 0, color: "var(--text-muted)", fontSize: 14 }}>
                No orders match the current filters.
              </p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Order #</th>
                      <th>Items</th>
                      <th>Total</th>
                      <th>Order Status</th>
                      <th>Payment Status</th>
                      <th>Payment Intent</th>
                      <th>Created</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredOrders.map((ord) => (
                      <tr
                        key={ord.id}
                        style={ord.refund_status === "requested" ? { background: "var(--warning-soft)" } : undefined}
                      >
                        <td className="mono">
                          {ord.order_number}
                          {ord.refund_status === "requested" && (
                            <div style={{ marginTop: 6 }}>
                              <span className="badge badge-amber">Refund requested</span>
                            </div>
                          )}
                        </td>
                        <td style={{ fontSize: 12 }}>
                          {ord.items.map((i) => `${i.quantity}x ${i.product_sku}`).join(", ")}
                        </td>
                        <td style={{ fontWeight: 600 }}>
                          {formatCents(ord.total_cents, ord.currency)}
                        </td>
                        <td>
                          <select
                            className="select"
                            style={{ width: 135, padding: "4px 8px", fontSize: 13 }}
                            value={ord.status}
                            disabled={busy}
                            onChange={(e) => void handleOrderStatusChange(ord.id, e.target.value)}
                          >
                            <option value="pending_payment">pending_payment</option>
                            <option value="confirmed">confirmed</option>
                            <option value="processing">processing</option>
                            <option value="shipped">shipped</option>
                            <option value="delivered">delivered</option>
                            <option value="cancelled">cancelled</option>
                            <option value="failed">failed</option>
                          </select>
                        </td>
                        <td>
                          <span
                            className={`badge ${
                              ord.payment_status === "paid"
                                ? "badge-green"
                                : ord.payment_status === "refunded"
                                  ? "badge-amber"
                                  : "badge-red"
                            }`}
                          >
                            {ord.payment_status}
                          </span>
                        </td>
                        <td className="mono" style={{ fontSize: 11 }}>
                          {ord.stripe_payment_intent_id || "—"}
                        </td>
                        <td style={{ fontSize: 12 }}>{formatDateTime(ord.created_at)}</td>
                        <td>
                          {ord.refund_status === "requested" && ord.refund_reason && (
                            <div style={{ fontSize: 12, marginBottom: 6, maxWidth: 180 }}>{ord.refund_reason}</div>
                          )}
                          {ord.payment_status === "paid" && (
                            <button
                              type="button"
                              className={`btn btn-sm ${ord.refund_status === "requested" ? "btn-primary" : ""}`}
                              disabled={busy}
                              onClick={() => void handleRefundOrder(ord)}
                            >
                              <RotateCcw size={13} />
                              {ord.refund_status === "requested" ? "Issue refund" : "Refund"}
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </main>
    </>
  );
}

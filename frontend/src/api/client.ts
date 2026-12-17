import type {
  AdminAuthResponse,
  AdminCustomerSummary,
  AdminUserPublic,
  CartResponse,
  CategorySummary,
  CustomerAuthResponse,
  CustomerPublic,
  GuestQuoteItem,
  GuestQuoteResponse,
  OrderListResponse,
  OrderPublic,
  ProductListResponse,
  ProductPublic,
} from "../types/api";

const rawBase = (import.meta.env.VITE_API_BASE_URL as string | undefined) || "";
const API_BASE = `${rawBase.replace(/\/$/, "")}/api/v1`;

export class ApiError extends Error {
  status: number;
  payload: unknown;

  constructor(message: string, status: number, payload: unknown) {
    super(message);
    this.status = status;
    this.payload = payload;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });

  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }

  if (!res.ok) {
    const detail =
      typeof data === "object" && data !== null && "detail" in data
        ? String((data as { detail: unknown }).detail)
        : `Request failed with status ${res.status}`;
    throw new ApiError(detail, res.status, data);
  }

  return data as T;
}

export const api = {
  // Customer Storefront
  getPaymentConfig: () =>
    request<{ stripe_publishable_key: string; stripe_enabled: boolean }>(
      "/storefront/payment-config",
    ),

  listStorefrontProducts: (params: {
    q?: string;
    category?: string;
    in_stock_only?: boolean;
    sort_by?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params.q) qs.set("q", params.q);
    if (params.category) qs.set("category", params.category);
    if (params.in_stock_only) qs.set("in_stock_only", "true");
    if (params.sort_by) qs.set("sort_by", params.sort_by);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<ProductListResponse>(`/storefront/products${suffix}`);
  },

  listStorefrontCategories: () =>
    request<CategorySummary[]>("/storefront/products/categories"),

  customerRegister: (payload: {
    email: string;
    full_name: string;
    password: string;
    phone?: string;
  }) =>
    request<CustomerAuthResponse>("/storefront/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  customerLogin: (payload: { email: string; password: string }) =>
    request<CustomerAuthResponse>("/storefront/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  customerMe: (token: string) =>
    request<CustomerPublic>("/storefront/auth/me", {
      headers: { Authorization: `Bearer ${token}` },
    }),

  customerGetCart: (token: string) =>
    request<CartResponse>("/storefront/cart", {
      headers: { Authorization: `Bearer ${token}` },
    }),

  customerAddCartItem: (token: string, productId: string, quantity: number) =>
    request<CartResponse>("/storefront/cart/items", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify({ product_id: productId, quantity }),
    }),

  customerUpdateCartItem: (token: string, itemId: string, quantity: number) =>
    request<CartResponse>(`/storefront/cart/items/${itemId}`, {
      method: "PATCH",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify({ quantity }),
    }),

  customerRemoveCartItem: (token: string, itemId: string) =>
    request<CartResponse>(`/storefront/cart/items/${itemId}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),

  customerCheckout: (
    token: string,
    idempotencyKey: string,
    payload: {
      cart_id?: string;
      payment_method: string;
      shipping_address: {
        recipient_name: string;
        line1: string;
        city: string;
        state: string;
        postal_code: string;
        country: string;
      };
      notes?: string;
    },
  ) =>
    request<OrderPublic>("/storefront/orders/checkout", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify(payload),
    }),

  guestQuote: (items: GuestQuoteItem[]) =>
    request<GuestQuoteResponse>("/storefront/guest-quote", {
      method: "POST",
      body: JSON.stringify({ items }),
    }),

  guestCheckout: (
    idempotencyKey: string,
    payload: {
      items: GuestQuoteItem[];
      email: string;
      phone?: string;
      payment_method: string;
      shipping_address: {
        recipient_name: string;
        line1: string;
        city: string;
        state: string;
        postal_code: string;
        country: string;
      };
      external_reference?: string;
      notes?: string;
    },
  ) =>
    request<OrderPublic>("/storefront/orders/guest-checkout", {
      method: "POST",
      headers: {
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify(payload),
    }),

  customerListOrders: (token: string) =>
    request<OrderListResponse>("/storefront/orders", {
      headers: { Authorization: `Bearer ${token}` },
    }),

  customerRequestRefund: (token: string, orderId: string, reason?: string) =>
    request<OrderPublic>("/storefront/orders/" + orderId + "/refund-request", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify({ reason: reason?.trim() || null }),
    }),

  // Admin Portal Auth & Store Management
  adminSignup: (payload: {
    email: string;
    full_name: string;
    password: string;
    signup_code?: string;
  }) =>
    request<AdminAuthResponse>("/admin/auth/signup", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  adminLogin: (payload: { email: string; password: string }) =>
    request<AdminAuthResponse>("/admin/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  adminMe: (token: string) =>
    request<AdminUserPublic>("/admin/auth/me", {
      headers: { Authorization: `Bearer ${token}` },
    }),

  adminListProducts: (token: string) =>
    request<ProductListResponse>("/admin/products?limit=200", {
      headers: { Authorization: `Bearer ${token}` },
    }),

  adminCreateProduct: (
    token: string,
    payload: {
      sku: string;
      name: string;
      description: string;
      category: string;
      price_cents: number;
      stock_quantity: number;
      image_url?: string | null;
    },
  ) =>
    request<ProductPublic>("/admin/products", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),

  adminUpdateProduct: (
    token: string,
    productId: string,
    payload: {
      name?: string;
      category?: string;
      price_cents?: number;
      is_active?: boolean;
    },
  ) =>
    request<ProductPublic>(`/admin/products/${productId}`, {
      method: "PATCH",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),

  adminUpdateInventory: (
    token: string,
    productId: string,
    stockQuantity: number,
  ) =>
    request<ProductPublic>(`/admin/products/${productId}/inventory`, {
      method: "PATCH",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify({ stock_quantity: stockQuantity }),
    }),

  adminDeleteProduct: (token: string, productId: string) =>
    request<{ message: string }>(`/admin/products/${productId}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),

  adminSeedCatalog: (token: string) =>
    request<{ created: number; skipped: number }>("/admin/products/seed", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),

  adminListCustomers: (token: string) =>
    request<AdminCustomerSummary[]>("/admin/customers", {
      headers: { Authorization: `Bearer ${token}` },
    }),

  adminCreateCustomer: (
    token: string,
    payload: {
      email: string;
      full_name: string;
      password: string;
      phone?: string;
    },
  ) =>
    request<CustomerPublic>("/admin/customers", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),

  adminUpdateCustomer: (
    token: string,
    customerId: string,
    payload: { is_active?: boolean; full_name?: string; phone?: string },
  ) =>
    request<CustomerPublic>(`/admin/customers/${customerId}`, {
      method: "PATCH",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),

  adminDeleteCustomer: (token: string, customerId: string) =>
    request<{ message: string }>(`/admin/customers/${customerId}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),

  adminListOrders: (token: string) =>
    request<OrderListResponse>("/admin/orders?limit=100", {
      headers: { Authorization: `Bearer ${token}` },
    }),

  adminUpdateOrder: (
    token: string,
    orderId: string,
    payload: { status?: string; payment_status?: string },
  ) =>
    request<OrderPublic>(`/admin/orders/${orderId}`, {
      method: "PATCH",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),

  adminRefundOrder: (token: string, orderId: string, reason?: string) =>
    request<OrderPublic>(`/admin/orders/${orderId}/refund`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify({ reason, restock: true }),
    }),
};

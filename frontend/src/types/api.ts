export interface HealthResponse {
  status: string;
  app_name: string;
  environment: string;
  database: string;
  stripe_test_mode_configured: boolean;
}

export interface ProductPublic {
  id: string;
  sku: string;
  name: string;
  description: string;
  category: string;
  price_cents: number;
  price_amount: number;
  currency: string;
  image_url: string | null;
  attributes: Record<string, unknown>;
  is_active: boolean;
  stock_quantity: number;
  reserved_quantity: number;
  available_quantity: number;
  in_stock: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProductListResponse {
  items: ProductPublic[];
  total: number;
  limit: number;
  offset: number;
}

export interface CategorySummary {
  category: string;
  product_count: number;
  in_stock_count: number;
}

export interface AgentKeyPublic {
  id: string;
  name: string;
  agent_identifier: string;
  key_prefix: string;
  scopes: string[];
  per_order_limit_cents: number;
  daily_limit_cents: number;
  allowed_categories: string[] | null;
  require_approval_above_limit: boolean;
  is_active: boolean;
  expires_at: string | null;
  last_used_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgentKeyCreatedResponse {
  api_key: string;
  warning: string;
  key: AgentKeyPublic;
}

export interface AgentIdentityResponse {
  key_id: string;
  name: string;
  agent_identifier: string;
  key_prefix: string;
  scopes: string[];
  per_order_limit_cents: number;
  daily_limit_cents: number;
  spent_today_cents: number;
  remaining_daily_limit_cents: number;
  allowed_categories: string[] | null;
  require_approval_above_limit: boolean;
  currency: string;
}

export interface CartItemResponse {
  id: string;
  product_id: string;
  sku: string;
  product_name: string;
  category: string;
  quantity: number;
  unit_price_cents: number;
  line_total_cents: number;
  available_quantity: number;
  in_stock: boolean;
}

export interface CartPricingSummary {
  subtotal_cents: number;
  tax_cents: number;
  shipping_cents: number;
  total_cents: number;
  currency: string;
  item_count: number;
}

export interface CartPolicyCheckResponse {
  allowed: boolean;
  requires_approval: boolean;
  reason: string | null;
  per_order_limit_cents: number;
  daily_limit_cents: number;
  spent_today_cents: number;
  remaining_daily_limit_cents: number;
  allowed_categories: string[] | null;
}

export interface CartResponse {
  id: string;
  channel: string;
  customer_id: string | null;
  agent_key_id: string | null;
  status: string;
  currency: string;
  items: CartItemResponse[];
  pricing: CartPricingSummary;
  policy_check: CartPolicyCheckResponse;
  created_at: string;
  updated_at: string;
}

export interface OrderItemPublic {
  id: string;
  product_id: string;
  product_name: string;
  product_sku: string;
  category: string;
  quantity: number;
  unit_price_cents: number;
  line_total_cents: number;
}

export interface GuestQuoteItem {
  product_id: string;
  quantity: number;
}

export interface GuestQuoteLineItem {
  product_id: string;
  sku: string;
  product_name: string;
  category: string;
  image_url: string | null;
  quantity: number;
  unit_price_cents: number;
  line_total_cents: number;
  available_quantity: number;
  in_stock: boolean;
}

export interface GuestQuoteResponse {
  items: GuestQuoteLineItem[];
  pricing: CartPricingSummary;
}

export interface OrderPublic {
  id: string;
  order_number: string;
  channel: string;
  customer_id: string | null;
  guest_email?: string | null;
  agent_key_id: string | null;
  cart_id: string | null;
  external_reference: string | null;
  status: string;
  payment_status: string;
  approval_status: string;
  approval_reason: string | null;
  subtotal_cents: number;
  tax_cents: number;
  shipping_cents: number;
  total_cents: number;
  currency: string;
  stripe_payment_intent_id: string | null;
  shipping_address: Record<string, string>;
  notes: string | null;
  refund_status: string;
  refund_reason: string | null;
  items: OrderItemPublic[];
  created_at: string;
  updated_at: string;
}

export interface OrderListResponse {
  items: OrderPublic[];
  total: number;
  limit: number;
  offset: number;
}

export interface AuditLogResponse {
  id: string;
  agent_key_id: string | null;
  actor_type: string;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  outcome: string;
  details: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export interface CustomerPublic {
  id: string;
  email: string;
  full_name: string;
  phone: string | null;
  default_shipping_address: Record<string, string>;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface CustomerAuthResponse {
  access_token: string;
  token_type: string;
  customer: CustomerPublic;
}

export interface AdminCustomerSummary {
  id: string;
  email: string;
  full_name: string;
  phone: string | null;
  is_active: boolean;
  order_count: number;
  total_spent_cents: number;
  created_at: string;
}

export interface AdminUserPublic {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface AdminAuthResponse {
  access_token: string;
  token_type: string;
  admin: AdminUserPublic;
}

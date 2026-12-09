# Zivva Agent-Ready E-commerce Platform

An API-first **Agent-Ready E-commerce Application** built to test **Zivva AI's autonomous shopping capabilities** with scoped API keys, configurable spending limits, allowed purchase categories, `Idempotency-Key` protection, optional human approval, and backend-owned Stripe Test Mode payments.

## Architecture Overview

1. **Zivva AI Agent** sends shopping requests using its scoped `X-API-Key` (or `Authorization: Bearer`) credential.
2. **FastAPI Backend (`backend/`)** owns the entire purchasing flow—Zivva never receives direct database access or Stripe secrets:
   - **API Key Auth & Guardrails**: HMAC-SHA256 hashed keys, least-privilege scopes (`products:read`, `cart:read`, `cart:write`, `orders:read`, `orders:write`), per-order & daily spending limits, category allowlists, and audit logs.
   - **Product Discovery**: Search, filter by category/price/stock, and inspect live inventory.
   - **Cart Management**: Server-side subtotal, tax, and shipping calculations plus live policy pre-checks.
   - **Autonomous Checkout & Orders**: Mandatory `Idempotency-Key`, atomic stock reservation/deduction, Stripe Test Mode payment verification, optional `pending_approval` queue, and order/payment status retrieval.
3. **Frontend (`frontend/`)** (`React + TypeScript + Vite`):
   - **Storefront**: Browse products, search/filter, and inspect raw agent-facing JSON payloads.
   - **Zivva Sandbox**: Interactively test Zivva's API journey (`GET /agent/me` → `GET /products` → `POST /carts/{id}/items` → `POST /orders/checkout`).
   - **Admin Console**: Issue/revoke Zivva API keys, configure limits & categories, approve/reject out-of-policy orders, seed/restock inventory, and inspect audit logs.

---

## Local Development

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.db.seed
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

- OpenAPI docs: `http://127.0.0.1:8000/docs`
- Run backend tests:
  ```powershell
  cd backend
  .\.venv\Scripts\pytest.exe -v
  ```

### 2. Frontend (React + TypeScript + Vite)

```powershell
cd frontend
npm install
npm run dev
```

- App URL: `http://localhost:5173` (Vite proxies `/api/*` to `http://127.0.0.1:8000`).

---

## Deployment (Render + Vercel)

### Backend + Shared Tiqora Supabase PostgreSQL on Render
The backend shares the existing **Tiqora Supabase** PostgreSQL database while keeping every E-commerce table and `alembic_version` completely isolated inside the `ecommerce` schema (`Tiqora` continues using `public` untouched).

1. Connect this repository in Render using [`render.yaml`](render.yaml) (Blueprint) or configure a Python Web Service with root directory `backend`.
2. Set environment variables on Render:
   - `DATABASE_URL`: your Tiqora Supabase **IPv4 Pooler** connection string (`postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres`)
   - `DB_SCHEMA`: `ecommerce`
   - `STRIPE_SECRET_KEY`: your Stripe Test Mode secret key (`sk_test_...`)
   - `STRIPE_WEBHOOK_SECRET`: your Stripe webhook signing secret (`whsec_...`) pointing to `https://<your-render-app>.onrender.com/api/v1/webhooks/stripe`
   - `CORS_ORIGINS`: your Vercel frontend URL (e.g., `https://velora-commerce.vercel.app`)
3. On startup, `alembic upgrade head` automatically creates `CREATE SCHEMA IF NOT EXISTS "ecommerce"` and runs all E-commerce migrations inside `ecommerce` without modifying `public`.
4. Seed the catalog via `POST /api/v1/admin/products/seed` (or **Seed Sample Catalog** in `/admin`).

### Frontend on Vercel
1. Import the repository in Vercel with **Root Directory** set to `frontend` (SPA rewrites configured in [`frontend/vercel.json`](frontend/vercel.json)).
2. Set `VITE_API_BASE_URL` to your Render backend URL (e.g., `https://zivva-ecommerce-api.onrender.com`).
3. Deploy and verify `API Online` in the top navigation bar.

import { useEffect, useState } from "react";
import { AdminConsoleView } from "./components/AdminConsoleView";
import { CancellationRefundPolicyView } from "./components/CancellationRefundPolicyView";
import { CheckoutView } from "./components/CheckoutView";
import { StorefrontView } from "./components/StorefrontView";

type RouteView = "store" | "checkout" | "admin" | "policy";

function getRouteFromPath(): RouteView {
  if (window.location.pathname.startsWith("/admin")) return "admin";
  if (window.location.pathname.startsWith("/checkout")) return "checkout";
  if (window.location.pathname.startsWith("/cancellation-refund-policy")) return "policy";
  return "store";
}

const PAGE_TITLES: Record<RouteView, string> = {
  store: "Velora — Electronics, Smartphones, Fashion & Essentials",
  checkout: "Checkout — Velora",
  admin: "Admin — Velora",
  policy: "Cancellation & Refund Policy — Velora",
};

export function App() {
  const [route, setRoute] = useState<RouteView>(getRouteFromPath);

  useEffect(() => {
    const onPopState = () => setRoute(getRouteFromPath());
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    document.title = PAGE_TITLES[route];
  }, [route]);

  const navigate = (target: RouteView, search = "") => {
    const nextPath =
      target === "admin"
        ? "/admin"
        : target === "checkout"
          ? "/checkout"
          : target === "policy"
            ? "/cancellation-refund-policy"
            : "/";
    const nextUrl = `${nextPath}${search}`;
    if (`${window.location.pathname}${window.location.search}` !== nextUrl) {
      window.history.pushState({}, "", nextUrl);
    }
    setRoute(target);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  if (route === "admin") {
    return (
      <div className="app-shell">
        <AdminConsoleView />
      </div>
    );
  }

  if (route === "checkout") {
    return (
      <div className="app-shell">
        <CheckoutView
          onBackToStore={() => navigate("store")}
          onOpenPolicy={() => navigate("policy")}
        />
      </div>
    );
  }

  if (route === "policy") {
    return (
      <div className="app-shell">
        <CancellationRefundPolicyView onBackToStore={() => navigate("store")} />
      </div>
    );
  }

  return (
    <div className="app-shell">
      <StorefrontView
        onOpenAdmin={() => navigate("admin")}
        onOpenCheckout={(productId, quantity = 1) => {
          if (productId) {
            const qs = new URLSearchParams({
              product_id: productId,
              quantity: String(quantity),
            });
            navigate("checkout", `?${qs.toString()}`);
          } else {
            navigate("checkout");
          }
        }}
        onOpenPolicy={() => navigate("policy")}
      />
    </div>
  );
}

export default App;

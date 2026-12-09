import { useEffect, useState } from "react";
import { AdminConsoleView } from "./components/AdminConsoleView";
import { CheckoutView } from "./components/CheckoutView";
import { StorefrontView } from "./components/StorefrontView";

type RouteView = "store" | "checkout" | "admin";

function getRouteFromPath(): RouteView {
  if (window.location.pathname.startsWith("/admin")) return "admin";
  if (window.location.pathname.startsWith("/checkout")) return "checkout";
  return "store";
}

export function App() {
  const [route, setRoute] = useState<RouteView>(getRouteFromPath);

  useEffect(() => {
    const onPopState = () => setRoute(getRouteFromPath());
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const navigate = (target: RouteView) => {
    const nextPath =
      target === "admin" ? "/admin" : target === "checkout" ? "/checkout" : "/";
    if (window.location.pathname !== nextPath) {
      window.history.pushState({}, "", nextPath);
    }
    setRoute(target);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  if (route === "admin") {
    return (
      <div className="app-shell">
        <AdminConsoleView onBackToStore={() => navigate("store")} />
      </div>
    );
  }

  if (route === "checkout") {
    return (
      <div className="app-shell">
        <CheckoutView onBackToStore={() => navigate("store")} />
      </div>
    );
  }

  return (
    <div className="app-shell">
      <StorefrontView
        onOpenAdmin={() => navigate("admin")}
        onOpenCheckout={() => navigate("checkout")}
      />
    </div>
  );
}

export default App;

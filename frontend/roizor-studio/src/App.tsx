import { lazy, Suspense, useEffect } from "react";
import { navigate, usePathname } from "@/lib/router";
import { useSession } from "@/lib/session";
import LoginPage from "@/pages/Login";
import OnboardingPage from "@/pages/Onboarding";
import StudioPage from "@/pages/Studio";
import { useUseCase } from "@/lib/spec";

/** The reference page loads only when it's opened */
const ComponentsPage = lazy(() => import("@/pages/Components"));

export default function App() {
  const path = usePathname().replace(/\/+$/, "") || "/";
  const session = useSession();
  const { spec } = useUseCase();
  // The Studio needs someone signed in, and a use case: without one, the start screen (/new) sets one up.
  // /login is only for signing in
  const to =
    !session && path !== "/login" && path !== "/components"
      ? "/login"
      : session && path === "/login"
        ? "/"
        : session && path === "/" && !spec
          ? "/new"
          : null;
  useEffect(() => {
    if (to) navigate(to, { replace: true });
  }, [to]);

  if (path === "/components")
    return (
      <Suspense fallback={null}>
        <ComponentsPage />
      </Suspense>
    );
  if (!session) return <LoginPage />;
  if (path === "/login" || to) return null;
  return path === "/new" ? <OnboardingPage /> : <StudioPage />;
}

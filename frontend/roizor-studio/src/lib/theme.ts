/*
 * Light or dark: affectUI's dark mode follows a .dark class on <html>.
 * With no pick of your own, the Studio follows the system's appearance, and changes with it. The light/dark button
 * in the rail picks the other theme, and that pick is remembered in this browser. Picking the theme the system
 * already uses forgets the pick, so the Studio follows the system again.
 */
import { useCallback, useSyncExternalStore } from "react";

export type Theme = "light" | "dark";

const KEY = "roizor-theme";
const listeners = new Set<() => void>();
const media = typeof window !== "undefined" ? window.matchMedia("(prefers-color-scheme: dark)") : null;

const stored = (): Theme | null => {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : null;
  } catch {
    return null;
  }
};
/** Your pick, or null to follow the system. Kept here too, so it holds for this visit when storage is blocked */
let pick: Theme | null = stored();
const system = (): Theme => (media?.matches ? "dark" : "light");
const current = (): Theme => pick ?? system();
const apply = () => {
  document.documentElement.classList.toggle("dark", current() === "dark");
  listeners.forEach((l) => l());
};

/** Call once at start-up: applies the theme, and follows the system's changes while there's no pick */
export function initTheme() {
  apply();
  media?.addEventListener("change", apply);
}

export function useTheme() {
  const theme = useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    current,
  );
  const setTheme = useCallback((t: Theme) => {
    pick = t === system() ? null : t;
    try {
      if (pick) localStorage.setItem(KEY, pick);
      else localStorage.removeItem(KEY);
    } catch {
      /* Storage blocked: the pick lasts for this visit */
    }
    apply();
  }, []);
  return { theme, setTheme, toggle: () => setTheme(theme === "dark" ? "light" : "dark") };
}

/*
 * Whether the navigation rail is open (each place with its name) or closed (icons only). The toggle at the rail's
 * top sets it, and it's kept in this browser, so it stays as you left it across pages and visits. Until it's been
 * set, each page picks: the start screen opens it when there's room, the Studio keeps it closed for the canvas.
 */
import { useState } from "react";

const KEY = "roizor-rail";

const read = (): boolean | null => {
  try {
    const v = localStorage.getItem(KEY);
    return v == null ? null : v === "open";
  } catch {
    return null;
  }
};

export function useRailOpen(fallback: boolean): [open: boolean, toggle: () => void] {
  const [saved, setSaved] = useState<boolean | null>(read);
  const open = saved ?? fallback;
  const toggle = () => {
    const next = !open;
    try {
      localStorage.setItem(KEY, next ? "open" : "closed");
    } catch {
      /* private mode: it still toggles for this visit */
    }
    setSaved(next);
  };
  return [open, toggle];
}

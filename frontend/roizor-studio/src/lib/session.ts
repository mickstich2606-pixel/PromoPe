/*
 * Who's signed in. The prototype signs in with an email address only: no password, no server. The address is
 * remembered in this browser until Log out, and names the account (priya.sharma@acme.com → Priya Sharma).
 */
import { useSyncExternalStore } from "react";

export type Session = { email: string; name: string };

const KEY = "roizor-session";
const listeners = new Set<() => void>();

/** A plausible email address: something@domain.tld */
export const isEmail = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v.trim());

/** "priya.sharma@acme.com" → "Priya Sharma" */
export function nameFromEmail(email: string) {
  return email
    .split("@")[0]
    .split(/[._+-]+/)
    .filter(Boolean)
    .map((w) => w[0].toUpperCase() + w.slice(1).toLowerCase())
    .join(" ");
}

let cache: { raw: string | null; session: Session | null } = { raw: null, session: null };

function read(): Session | null {
  const raw = localStorage.getItem(KEY);
  if (raw === cache.raw) return cache.session;
  let session: Session | null = null;
  try {
    const v = raw ? (JSON.parse(raw) as { email?: unknown }) : null;
    if (v && typeof v.email === "string" && isEmail(v.email)) session = { email: v.email, name: nameFromEmail(v.email) || v.email };
  } catch {
    session = null;
  }
  cache = { raw, session };
  return session;
}

const notify = () => listeners.forEach((l) => l());

export function signIn(email: string) {
  localStorage.setItem(KEY, JSON.stringify({ email: email.trim().toLowerCase() }));
  notify();
}

export function signOut() {
  localStorage.removeItem(KEY);
  notify();
}

export function useSession(): Session | null {
  return useSyncExternalStore((l) => {
    listeners.add(l);
    // Signing in or out in another tab counts too
    const storage = (e: StorageEvent) => e.key === KEY && l();
    window.addEventListener("storage", storage);
    return () => {
      listeners.delete(l);
      window.removeEventListener("storage", storage);
    };
  }, read);
}

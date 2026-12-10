"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { getSession, type SessionInfo } from "@/lib/api";

type Ctx = { session: SessionInfo | null; refresh: () => Promise<void> };

const SessionContext = createContext<Ctx>({ session: null, refresh: async () => {} });

export function useSession(): Ctx {
  return useContext(SessionContext);
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<SessionInfo | null>(null);

  const refresh = useCallback(async () => {
    try {
      setSession(await getSession());
    } catch {
      setSession(null);
    }
  }, []);

  useEffect(() => {
    void refresh();
    // A page restored from the back/forward cache could still show results from before a
    // logout: reload it so the server decides what to show.
    const onShow = (e: PageTransitionEvent) => {
      if (e.persisted) window.location.reload();
    };
    window.addEventListener("pageshow", onShow);
    return () => window.removeEventListener("pageshow", onShow);
  }, [refresh]);

  return <SessionContext.Provider value={{ session, refresh }}>{children}</SessionContext.Provider>;
}

"use client";

import { createContext, useContext, type ReactNode } from "react";

/** The per-request CSP nonce (set by proxy.ts), for libraries that inject <style> elements. */
const NonceContext = createContext<string>("");

export function NonceProvider({ nonce, children }: { nonce: string; children: ReactNode }) {
  return <NonceContext.Provider value={nonce}>{children}</NonceContext.Provider>;
}

export function useNonce(): string {
  return useContext(NonceContext);
}

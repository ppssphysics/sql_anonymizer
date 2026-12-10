import "@fontsource-variable/ibm-plex-sans/wght.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import "./globals.css";

import type { Metadata } from "next";
import { headers } from "next/headers";
import { Suspense, type ReactNode } from "react";
import { NonceProvider } from "@/components/nonce";
import { SessionProvider } from "@/components/SessionProvider";
import { AppShell } from "@/components/shell/app-shell";
import { ToastProvider } from "@/components/ui/toast";

export const metadata: Metadata = {
  title: "SQL Anonymizer",
  description: "Anonymize T-SQL before asking an AI, then restore the real names.",
  robots: { index: false, follow: false },
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Reading the request headers makes every page dynamically rendered, which the per-request
  // CSP nonce set in proxy.ts requires. The nonce is also handed to the SQL editor, which
  // injects its own <style> elements.
  const nonce = (await headers()).get("x-nonce") ?? "";
  return (
    <html lang="en">
      <body>
        <NonceProvider nonce={nonce}>
          <SessionProvider>
            <ToastProvider>
              <Suspense>
                <AppShell>{children}</AppShell>
              </Suspense>
            </ToastProvider>
          </SessionProvider>
        </NonceProvider>
      </body>
    </html>
  );
}

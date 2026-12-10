import { NextRequest, NextResponse } from "next/server";

/**
 * Runs on page requests only (see `config.matcher`): never on /api/*.
 * Next buffers the body of every request the proxy runs on and truncates it beyond 10 MB, so
 * uploads must bypass it and go straight to the /api rewrite.
 *
 * Redirects to /login when there is no session cookie at all. This is only a convenience: the
 * API enforces authentication on every request, and the app also redirects on any 401.
 *
 * Sets a strict, nonce-based Content Security Policy. Next.js reads the nonce from the request's
 * CSP header and applies it to its own scripts; pages must be dynamically rendered for that
 * (the root layout reads headers()).
 */
const SESSION_COOKIE = "sqlanon_session";

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (!request.cookies.has(SESSION_COOKIE) && pathname !== "/login") {
    const url = request.nextUrl.clone();
    url.pathname = "/login";
    url.search = pathname === "/" ? "" : `?next=${encodeURIComponent(pathname + search)}`;
    return NextResponse.redirect(url);
  }
  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const isDev = process.env.NODE_ENV === "development";
  const csp = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDev ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' 'nonce-${nonce}'`,
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    // No upgrade-insecure-requests: TLS is terminated by the reverse proxy, and the directive
    // would break plain-HTTP use on 127.0.0.1.
  ].join("; ");

  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", csp);

  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", csp);
  response.headers.set("X-Content-Type-Options", "nosniff");
  response.headers.set("X-Frame-Options", "DENY");
  response.headers.set("Referrer-Policy", "no-referrer");
  response.headers.set("Cache-Control", "no-store");
  return response;
}

export const config = {
  matcher: [
    {
      source: "/((?!api|_next/static|_next/image|favicon.ico).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};

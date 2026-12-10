/** Only same-site paths are allowed as a post-login destination (no open redirects). */
export function safeNext(next: string | null | undefined): string {
  if (!next) return "/";
  let path: string;
  try {
    path = decodeURIComponent(next);
  } catch {
    return "/";
  }
  if (
    !path.startsWith("/") ||
    path.startsWith("//") ||
    path.includes("\\") ||
    /[\u0000-\u001f]/.test(path) ||
    path.startsWith("/login") ||
    path.startsWith("/api")
  ) {
    return "/";
  }
  return path;
}

export function loginUrl(currentPath: string): string {
  const next = safeNext(currentPath);
  return next === "/" ? "/login" : `/login?next=${encodeURIComponent(next)}`;
}

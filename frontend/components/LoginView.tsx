"use client";

import { useState, type FormEvent } from "react";
import { login } from "@/lib/api";
import { safeNext } from "@/lib/nav";
import { ErrorBanner } from "./ErrorBanner";

export function LoginView({ next }: { next: string | null }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(ev: FormEvent) {
    ev.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const session = await login(username, password);
      const target = session.user?.must_change_password ? "/account/password" : safeNext(next);
      window.location.assign(target);
    } catch (e) {
      setError(e);
      setPassword("");
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Log in</h1>
      <ErrorBanner error={error} />
      <form className="card narrow" onSubmit={submit}>
        <label htmlFor="username">Username</label>
        <input
          type="text"
          id="username"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          required
          value={username}
          onChange={(e) => setUsername(e.target.value)}
        />
        <label htmlFor="password">Password</label>
        <input
          type="password"
          id="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <div className="form-actions">
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Logging in…" : "Log in"}
          </button>
        </div>
        <p className="muted small">Accounts are created by an administrator.</p>
      </form>
    </>
  );
}

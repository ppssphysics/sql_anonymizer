"use client";

import { useState, type FormEvent } from "react";
import { changePassword } from "@/lib/api";
import { Banner } from "./Banner";
import { ErrorBanner } from "./ErrorBanner";
import { useSession } from "./SessionProvider";

const MIN_LENGTH = 12;

export function PasswordView() {
  const { session } = useSession();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const forced = session?.user?.must_change_password === true;

  async function submit(ev: FormEvent) {
    ev.preventDefault();
    if (next !== confirm) {
      setError(new Error("The two new passwords do not match."));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await changePassword(current, next);
      window.location.assign("/");
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Change your password</h1>
      {forced && <Banner kind="amber">You are using a temporary password. Choose your own to continue.</Banner>}
      <ErrorBanner error={error} />
      <form className="card narrow" onSubmit={submit}>
        <label htmlFor="current-password">Current password</label>
        <input
          type="password"
          id="current-password"
          autoComplete="current-password"
          required
          value={current}
          onChange={(e) => setCurrent(e.target.value)}
        />
        <label htmlFor="new-password">New password (at least {MIN_LENGTH} characters)</label>
        <input
          type="password"
          id="new-password"
          autoComplete="new-password"
          required
          minLength={MIN_LENGTH}
          value={next}
          onChange={(e) => setNext(e.target.value)}
        />
        <label htmlFor="confirm-password">Repeat the new password</label>
        <input
          type="password"
          id="confirm-password"
          autoComplete="new-password"
          required
          minLength={MIN_LENGTH}
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
        />
        <div className="form-actions">
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Saving…" : "Change password"}
          </button>
        </div>
      </form>
    </>
  );
}

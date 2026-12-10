"use client";

import { Check, Circle, KeyRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { changePassword } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useSession } from "../SessionProvider";
import { Alert } from "../ui/alert";
import { Button } from "../ui/button";
import { Card } from "../ui/card";
import { ErrorAlert } from "../ui/error-alert";
import { Field, TextInput } from "../ui/field";

const MIN_LENGTH = 12;

export function PasswordView() {
  const { session } = useSession();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const forced = session?.user?.must_change_password === true;

  const rules = [
    { ok: next.length >= MIN_LENGTH, label: `At least ${MIN_LENGTH} characters` },
    { ok: next.length > 0 && next !== current, label: "Different from the current password" },
    { ok: next.length > 0 && next === confirm, label: "Both new passwords match" },
  ];
  const valid = current.length > 0 && rules.every((r) => r.ok);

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
    <div className="mx-auto max-w-md py-6">
      <Card className="p-6 animate-slide-up">
        <div className="flex items-center gap-3">
          <span className="grid size-10 place-items-center rounded-xl bg-accent-soft text-accent">
            <KeyRound className="size-5" aria-hidden />
          </span>
          <div>
            <h1 className="text-lg font-semibold text-ink">Change your password</h1>
            <p className="text-sm text-muted">{session?.user?.username}</p>
          </div>
        </div>
        <form onSubmit={submit} className="mt-6 space-y-4">
          {forced && (
            <Alert tone="warn" title="Choose your own password to continue">
              You are using a temporary password set by an administrator.
            </Alert>
          )}
          <ErrorAlert error={error} />
          <Field label="Current password" htmlFor="current-password">
            <TextInput id="current-password" type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />
          </Field>
          <Field label="New password" htmlFor="new-password">
            <TextInput id="new-password" type="password" autoComplete="new-password" required minLength={MIN_LENGTH} value={next} onChange={(e) => setNext(e.target.value)} />
          </Field>
          <Field label="Repeat the new password" htmlFor="confirm-password">
            <TextInput id="confirm-password" type="password" autoComplete="new-password" required minLength={MIN_LENGTH} value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          </Field>
          <ul className="space-y-1.5 rounded-lg bg-surface-muted px-3 py-2.5" aria-label="Password rules">
            {rules.map((r) => (
              <li key={r.label} className={cn("flex items-center gap-2 text-xs", r.ok ? "text-ok-text" : "text-muted")}>
                {r.ok ? <Check className="size-3.5 text-ok" aria-hidden /> : <Circle className="size-3.5 text-faint" aria-hidden />}
                {r.label}
              </li>
            ))}
          </ul>
          <Button type="submit" variant="primary" size="lg" loading={busy} disabled={!valid} className="w-full">
            {busy ? "Saving…" : "Change password"}
          </Button>
        </form>
      </Card>
    </div>
  );
}

"use client";

import { EyeOff, Lock, LogIn, RotateCcw, ShieldCheck, VenetianMask } from "lucide-react";
import { useState, type FormEvent } from "react";
import { login } from "@/lib/api";
import { safeNext } from "@/lib/nav";
import { Button } from "../ui/button";
import { ErrorAlert } from "../ui/error-alert";
import { Field, TextInput } from "../ui/field";

const POINTS = [
  { icon: EyeOff, title: "Names never reach the AI", text: "Tables, columns, variables and values become placeholders before you copy anything." },
  { icon: RotateCcw, title: "Exact restore", text: "The AI's answer gets your real names back, with near misses flagged." },
  { icon: ShieldCheck, title: "Encrypted and audited", text: "Mappings are stored encrypted on this server; every action is logged without content." },
];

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
      window.location.assign(session.user?.must_change_password ? "/account/password" : safeNext(next));
    } catch (e) {
      setError(e);
      setPassword("");
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
      <aside className="relative hidden overflow-hidden bg-ink px-14 py-12 text-white lg:flex lg:flex-col">
        <div className="flex items-center gap-2.5">
          <span className="grid size-9 place-items-center rounded-lg bg-white text-ink">
            <VenetianMask className="size-5" aria-hidden />
          </span>
          <span className="text-base font-semibold tracking-tight">SQL Anonymizer</span>
        </div>
        <div className="my-auto max-w-md">
          <h1 className="text-3xl leading-tight font-semibold tracking-tight">
            Ask an AI to optimize your T-SQL, without showing it your schema.
          </h1>
          <ul className="mt-10 space-y-6">
            {POINTS.map(({ icon: Icon, title, text }) => (
              <li key={title} className="flex gap-4">
                <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-white/10">
                  <Icon className="size-4" aria-hidden />
                </span>
                <span>
                  <span className="block text-sm font-semibold">{title}</span>
                  <span className="mt-0.5 block text-sm text-white/65">{text}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
        <pre aria-hidden className="pointer-events-none absolute -right-10 -bottom-6 font-mono text-[13px] leading-6 text-white/[0.07] select-none">
          {"SELECT a_0001.col_0001,\n       SUM(a_0002.col_0005)\nFROM dbo.obj_0001 a_0001\nJOIN dbo.obj_0002 a_0002\n  ON a_0002.col_0003 = a_0001.col_0003\nWHERE a_0002.col_0007 >= 'str_0001'"}
        </pre>
        <p className="flex items-center gap-2 text-xs text-white/50">
          <Lock className="size-3.5" aria-hidden />
          Internal tool. Nothing you submit leaves this server.
        </p>
      </aside>

      <div className="flex items-center justify-center px-6 py-12">
        <form onSubmit={submit} className="w-full max-w-sm animate-slide-up">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <span className="grid size-9 place-items-center rounded-lg bg-ink text-white">
              <VenetianMask className="size-5" aria-hidden />
            </span>
            <span className="text-base font-semibold">SQL Anonymizer</span>
          </div>
          <h2 className="text-2xl font-semibold tracking-tight text-ink">Log in</h2>
          <p className="mt-1 text-sm text-muted">Accounts are created by an administrator.</p>
          <div className="mt-6 space-y-4">
            <ErrorAlert error={error} />
            <Field label="Username" htmlFor="username">
              <TextInput
                id="username"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                autoFocus
                required
                className="h-11"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
              />
            </Field>
            <Field label="Password" htmlFor="password">
              <TextInput
                id="password"
                type="password"
                autoComplete="current-password"
                required
                className="h-11"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>
            <Button type="submit" variant="primary" size="lg" icon={LogIn} loading={busy} className="w-full">
              {busy ? "Logging in…" : "Log in"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

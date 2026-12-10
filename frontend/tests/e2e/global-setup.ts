/**
 * Creates (or resets) the end-to-end test accounts through the real CLI, with random passwords,
 * then completes the forced password change through the real API. Nothing test-only exists in
 * the application.
 *
 * E2E_CLI is the command prefix that runs the API's CLI, for example:
 *   E2E_CLI="docker compose exec -T api python -m app.cli"
 */
import { execSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import type { FullConfig } from "@playwright/test";

function cli(prefix: string, args: string, stdin?: string): void {
  execSync(`${prefix} ${args}`, { input: stdin, stdio: ["pipe", "ignore", "pipe"] });
}

function ensureUser(prefix: string, name: string, password: string, admin = false): void {
  try {
    cli(prefix, `create-user ${name}${admin ? " --admin" : ""} --password-stdin`, `${password}\n`);
  } catch {
    cli(prefix, `set-password ${name} --password-stdin`, `${password}\n`); // already exists
    cli(prefix, `enable-user ${name}`);
  }
}

async function completePasswordChange(baseURL: string, name: string, temp: string, final: string) {
  let cookie = "";
  const call = async (path: string, init: RequestInit = {}) => {
    const res = await fetch(new URL(path, baseURL), { ...init, headers: { ...(init.headers ?? {}), cookie } });
    const set = res.headers.getSetCookie().find((c) => c.startsWith("sqlanon_session="));
    if (set) cookie = set.split(";")[0]!;
    return res;
  };
  const csrf = async () => ((await (await call("/api/session")).json()) as { csrf_token: string }).csrf_token;
  const json = { "Content-Type": "application/json" };
  let res = await call("/api/login", {
    method: "POST",
    headers: { ...json, "X-CSRF-Token": await csrf() },
    body: JSON.stringify({ username: name, password: temp }),
  });
  if (!res.ok) throw new Error(`e2e setup: login as ${name} failed (${res.status})`);
  res = await call("/api/account/password", {
    method: "POST",
    headers: { ...json, "X-CSRF-Token": await csrf() },
    body: JSON.stringify({ current_password: temp, new_password: final }),
  });
  if (res.status !== 204) throw new Error(`e2e setup: password change for ${name} failed (${res.status})`);
}

export default async function globalSetup(config: FullConfig) {
  const prefix = process.env.E2E_CLI;
  if (!prefix) throw new Error('Set E2E_CLI, e.g. E2E_CLI="docker compose exec -T api python -m app.cli"');
  const baseURL = config.projects[0]!.use.baseURL!;
  const rnd = () => randomBytes(12).toString("hex");

  const userTemp = rnd();
  const userFinal = rnd();
  ensureUser(prefix, "e2e-user", userTemp);
  await completePasswordChange(baseURL, "e2e-user", userTemp, userFinal);
  process.env.E2E_USER = "e2e-user";
  process.env.E2E_PASSWORD = userFinal;

  const adminTemp = rnd();
  const adminFinal = rnd();
  ensureUser(prefix, "e2e-admin", adminTemp, true);
  await completePasswordChange(baseURL, "e2e-admin", adminTemp, adminFinal);
  process.env.E2E_ADMIN = "e2e-admin";
  process.env.E2E_ADMIN_PASSWORD = adminFinal;

  const newbieTemp = rnd(); // left with a pending forced change, for the first-login test
  ensureUser(prefix, "e2e-newbie", newbieTemp);
  process.env.E2E_NEWBIE = "e2e-newbie";
  process.env.E2E_NEWBIE_PASSWORD = newbieTemp;
}

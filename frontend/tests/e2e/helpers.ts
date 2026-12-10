import { expect, type Page, type TestInfo } from "@playwright/test";

/** Records CSP violations, console errors and requests to other origins for the whole test. */
export async function guard(page: Page, testInfo: TestInfo) {
  const origin = new URL(testInfo.project.use.baseURL as string).origin;
  const foreign: string[] = [];
  const consoleErrors: string[] = [];
  page.on("request", (req) => {
    const url = req.url();
    if (!url.startsWith(origin) && !url.startsWith("data:") && !url.startsWith("blob:")) foreign.push(url);
  });
  // Script errors and console.error calls. Chromium's own "Failed to load resource: ... 4xx"
  // lines are skipped: expected refusals (401/403/413) are asserted through behaviour instead.
  page.on("pageerror", (err) => consoleErrors.push(err.message));
  page.on("console", (msg) => {
    if (msg.type() === "error" && !msg.text().startsWith("Failed to load resource")) consoleErrors.push(msg.text());
  });
  await page.addInitScript(() => {
    (window as unknown as { __csp: string[] }).__csp = [];
    document.addEventListener("securitypolicyviolation", (e) => {
      (window as unknown as { __csp: string[] }).__csp.push(`${e.violatedDirective} ${e.blockedURI}`);
    });
  });
  return {
    async assertClean() {
      const csp = await page.evaluate(() => (window as unknown as { __csp: string[] }).__csp);
      expect(csp, "CSP violations").toEqual([]);
      expect(foreign, "requests to other hosts").toEqual([]);
      expect(consoleErrors, "console errors").toEqual([]);
      const storage = await page.evaluate(async () => ({
        local: localStorage.length,
        session: sessionStorage.length,
        idb: (await indexedDB.databases()).length,
      }));
      expect(storage, "browser storage").toEqual({ local: 0, session: 0, idb: 0 });
    },
  };
}

export async function logIn(page: Page, user = process.env.E2E_USER!, password = process.env.E2E_PASSWORD!) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
  await page.waitForURL((url) => url.pathname !== "/login");
}

/** The text of the lines a CodeMirror editor has rendered, by its label. CodeMirror only renders
 * lines near the viewport, so for long text this is a prefix: compare long text with the
 * downloaded file instead. */
export async function editorText(page: Page, label: string): Promise<string> {
  const content = page.getByLabel(label, { exact: true });
  await content.waitFor();
  return content.locator(".cm-line").evaluateAll((lines) => lines.map((l) => l.textContent ?? "").join("\n"));
}

export async function logOut(page: Page) {
  await page.getByRole("button", { name: /Account menu/ }).click();
  await page.getByRole("menuitem", { name: "Log out" }).click();
}

/** Create a job from My List; lands on its first step (Anonymize by default). */
export async function newJob(page: Page, title: string, opts: { reference?: string; target?: string; restoreFirst?: boolean } = {}) {
  await page.goto("/");
  await page.getByRole("button", { name: "New job" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Title").fill(title);
  if (opts.reference) await dialog.getByLabel("Reference").fill(opts.reference);
  if (opts.target) await dialog.getByLabel("Target database / server").fill(opts.target);
  if (opts.restoreFirst) await dialog.getByRole("radio", { name: /Restore an AI answer/ }).click();
  await dialog.getByRole("button", { name: opts.restoreFirst ? "Create and restore" : "Create and anonymize" }).click();
  await page.waitForURL(opts.restoreFirst ? /\/deanonymize\?job=/ : /\/anonymize\?job=/);
}

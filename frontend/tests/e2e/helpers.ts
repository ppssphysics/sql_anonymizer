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
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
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
      expect(consoleErrors.filter((e) => !e.includes("413")), "console errors").toEqual([]);
      const storage = await page.evaluate(async () => ({
        local: localStorage.length,
        session: sessionStorage.length,
        idb: (await indexedDB.databases()).length,
      }));
      expect(storage, "browser storage").toEqual({ local: 0, session: 0, idb: 0 });
    },
  };
}

import { expect, test } from "@playwright/test";
import { execSync } from "node:child_process";
import { editorText, guard, logIn, newJob } from "./helpers";

// E2E_RESTART_CMD restarts the API, e.g. "docker compose restart api web".
test("a job survives a restart and is usable from another browser", async ({ browser }, testInfo) => {
  test.skip(!process.env.E2E_RESTART_CMD, "set E2E_RESTART_CMD to run");
  const baseURL = testInfo.project.use.baseURL!;

  // Browser 1: anonymize
  const ctx1 = await browser.newContext({ baseURL });
  const page1 = await ctx1.newPage();
  await logIn(page1);
  await newJob(page1, "Survives a restart");
  await page1.getByLabel("T-SQL script", { exact: true }).fill("SELECT o.OrderTotal FROM Sales.Orders o WHERE o.Region = 'Persisted-EMEA'");
  await page1.getByRole("button", { name: "Anonymize", exact: true }).click();
  await page1.getByText("Leak check passed").waitFor();
  const anonymized = await editorText(page1, "Anonymized SQL");
  await ctx1.close();

  // Restart the containers: in-memory state is gone
  execSync(process.env.E2E_RESTART_CMD!, { stdio: "ignore" });
  await expect
    .poll(async () => (await fetch(new URL("/api/healthz", baseURL)).catch(() => null))?.status ?? 0, { timeout: 60_000 })
    .toBe(200);

  // Browser 2: find the job in My List and restore with its stored mapping
  const ctx2 = await browser.newContext({ baseURL });
  const page2 = await ctx2.newPage();
  const g = await guard(page2, testInfo);
  await logIn(page2);
  await expect(page2.getByRole("heading", { name: "My List" })).toBeVisible();
  const row = page2.getByRole("row").filter({ hasText: "Survives a restart" }).first();
  await row.getByRole("link", { name: "Restore" }).click();
  await expect(page2).toHaveURL(/\/deanonymize\?job=/);
  // the "AI" renamed the alias everywhere
  await page2.getByLabel("SQL returned by the AI", { exact: true }).fill(anonymized.replaceAll("a_0001", "ord"));
  await page2.getByRole("button", { name: "Restore names" }).click();
  await expect
    .poll(() => editorText(page2, "Restored SQL"))
    .toBe("SELECT ord.OrderTotal FROM Sales.Orders ord WHERE ord.Region = 'Persisted-EMEA'");
  await g.assertClean();
  await ctx2.close();
});

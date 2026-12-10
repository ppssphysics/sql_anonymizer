import { expect, test } from "@playwright/test";
import { guard, logIn, newJob } from "./helpers";

test("an admin can tell who anonymized what, when, and whether the mapping was downloaded", async ({ browser }, testInfo) => {
  const baseURL = testInfo.project.use.baseURL!;

  const userCtx = await browser.newContext({ baseURL });
  const user = await userCtx.newPage();
  await logIn(user);
  await newJob(user, "Audit probe job");
  await user.getByLabel("T-SQL script", { exact: true }).fill("SELECT p.AuditProbeColumn FROM dbo.AuditProbeTable p");
  await user.getByRole("button", { name: "Anonymize", exact: true }).click();
  await expect(user.getByText("Leak check passed")).toBeVisible();
  await Promise.all([user.waitForEvent("download"), user.getByRole("link", { name: "Download mapping (.json)" }).click()]);
  await userCtx.close();

  const adminCtx = await browser.newContext({ baseURL });
  const admin = await adminCtx.newPage();
  const g = await guard(admin, testInfo);
  await logIn(admin, process.env.E2E_ADMIN!, process.env.E2E_ADMIN_PASSWORD!);
  await admin.getByRole("link", { name: "Audit log" }).click();
  await expect(admin.getByRole("heading", { name: "Audit log" })).toBeVisible();
  await admin.getByLabel("User").fill(process.env.E2E_USER!);
  await admin.getByRole("button", { name: "Filter", exact: true }).click();

  const rows = admin.locator("table.audit tbody tr");
  await expect(rows.first()).toContainText("Downloaded mapping");
  await expect(rows.nth(1)).toContainText("Anonymized a script");
  await expect(rows.nth(1)).toContainText(process.env.E2E_USER!);
  const jobDownload = await rows.first().locator("td").nth(4).textContent();
  const jobAnonymize = await rows.nth(1).locator("td").nth(4).textContent();
  expect(jobDownload).toBe(jobAnonymize);
  expect(await admin.content()).not.toContain("AuditProbe");
  await g.assertClean();
  await adminCtx.close();
});

test("a regular user cannot open the audit log", async ({ page }, testInfo) => {
  const g = await guard(page, testInfo);
  await logIn(page);
  await expect(page.getByRole("link", { name: "Audit log" })).toHaveCount(0);
  await page.goto("/admin/audit");
  await expect(page.getByRole("alert").filter({ hasText: "Administrators only." })).toBeVisible();
  await expect(page.locator("table.audit")).toHaveCount(0);
  await g.assertClean();
});

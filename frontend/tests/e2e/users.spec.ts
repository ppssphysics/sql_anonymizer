import { expect, test } from "@playwright/test";
import { randomBytes } from "node:crypto";
import { guard, logIn } from "./helpers";

test("an admin creates an account; the person logs in, changes the password; the admin disables it", async ({ browser }, testInfo) => {
  const baseURL = testInfo.project.use.baseURL!;
  const name = `e2e-made-${randomBytes(3).toString("hex")}`;

  // Admin creates the account
  const adminCtx = await browser.newContext({ baseURL });
  const admin = await adminCtx.newPage();
  const g = await guard(admin, testInfo);
  await logIn(admin, process.env.E2E_ADMIN!, process.env.E2E_ADMIN_PASSWORD!);
  await admin.getByRole("link", { name: "Users" }).click();
  await expect(admin.getByRole("heading", { name: "Users" })).toBeVisible();
  await admin.getByRole("button", { name: "New user" }).click();
  await admin.getByLabel("Username").fill(name);
  await admin.getByRole("button", { name: "Create user" }).click();
  await expect(admin.getByText(`${name} was created`)).toBeVisible();
  const temporary = (await admin.getByLabel("Temporary password").textContent())!.trim();
  expect(temporary.length).toBeGreaterThanOrEqual(12);
  await admin.getByRole("button", { name: "Done" }).click();
  const row = admin.locator("table.users tr", { hasText: name });
  await expect(row).toContainText("Must change password");

  // The person logs in with it and must choose their own password
  const userCtx = await browser.newContext({ baseURL });
  const person = await userCtx.newPage();
  await logIn(person, name, temporary);
  await expect(person).toHaveURL(/\/account\/password$/);
  const own = `${temporary}-mine`;
  await person.getByLabel("Current password").fill(temporary);
  await person.getByLabel("New password", { exact: true }).fill(own);
  await person.getByLabel("Repeat the new password").fill(own);
  await person.getByRole("button", { name: "Change password" }).click();
  await expect(person.getByRole("heading", { name: "My List" })).toBeVisible();

  // The admin disables the account: the person's open session stops working
  await admin.reload();
  await row.getByRole("button", { name: "Disable" }).click();
  await admin.getByRole("button", { name: "Disable account" }).click();
  await expect(row).toContainText("Disabled");
  await person.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Anonymize" }).click();
  await expect(person).toHaveURL(/\/login/);

  // and the audit log says who did it
  await admin.getByRole("link", { name: "Audit log" }).click();
  await admin.getByLabel("User").fill(name);
  await admin.getByRole("button", { name: "Filter", exact: true }).click();
  await expect(admin.locator("table.audit tbody tr").first()).toContainText("Account disabled");
  await expect(admin.locator("table.audit tbody tr").first()).toContainText(`admin=${process.env.E2E_ADMIN}`);

  await g.assertClean();
  await adminCtx.close();
  await userCtx.close();
});

test("a regular user cannot open the Users page", async ({ page }, testInfo) => {
  const g = await guard(page, testInfo);
  await logIn(page);
  await expect(page.getByRole("link", { name: "Users" })).toHaveCount(0);
  await page.goto("/admin/users");
  await expect(page.getByRole("alert").filter({ hasText: "Administrators only." })).toBeVisible();
  await expect(page.locator("table.users")).toHaveCount(0);
  await g.assertClean();
});

import { expect, test } from "@playwright/test";
import { guard, logIn, logOut, newJob } from "./helpers";

test("a logged-out visitor is sent to the login page, then back where they were going", async ({ page }, testInfo) => {
  const g = await guard(page, testInfo);
  await page.goto("/deanonymize");
  await expect(page).toHaveURL(/\/login\?next=%2Fdeanonymize$/);
  await page.getByLabel("Username").fill(process.env.E2E_USER!);
  await page.getByLabel("Password", { exact: true }).fill(process.env.E2E_PASSWORD!);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page).toHaveURL(/\/deanonymize$/);
  await expect(page.getByRole("heading", { name: "Restore the real names" })).toBeVisible();
  await expect(page.getByRole("button", { name: `Account menu for ${process.env.E2E_USER}` })).toBeVisible();
  await g.assertClean();
});

test("wrong credentials show one generic message", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill(process.env.E2E_USER!);
  await page.getByLabel("Password", { exact: true }).fill("definitely not the password");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Invalid" })).toContainText(
    "Invalid username or password, or the account is temporarily locked.",
  );
  await expect(page).toHaveURL(/\/login/);
});

test("after logging out, Back shows nothing from the session", async ({ page }, testInfo) => {
  const g = await guard(page, testInfo);
  await logIn(page);
  await newJob(page, "Back-button check");
  await page.getByLabel("T-SQL script", { exact: true }).fill("SELECT c.SecretColumn FROM dbo.SecretTable c");
  await page.getByRole("button", { name: "Anonymize", exact: true }).click();
  await expect(page.getByLabel("Anonymized SQL", { exact: true })).toBeVisible();
  await logOut(page);
  await expect(page).toHaveURL(/\/login$/);
  await page.goBack();
  await page.waitForLoadState("networkidle");
  await expect(page).toHaveURL(/\/login/);
  const html = await page.content();
  expect(html).not.toContain("SecretTable");
  expect(html).not.toContain("SecretColumn");
  await g.assertClean();
});

test("a temporary password must be changed at first login", async ({ page }, testInfo) => {
  const g = await guard(page, testInfo);
  await logIn(page, process.env.E2E_NEWBIE!, process.env.E2E_NEWBIE_PASSWORD!);
  await expect(page).toHaveURL(/\/account\/password$/);
  await expect(page.getByText("You are using a temporary password")).toBeVisible();
  await page.goto("/");
  await expect(page).toHaveURL(/\/account\/password$/);

  const newPassword = `${process.env.E2E_NEWBIE_PASSWORD} changed`;
  await page.getByLabel("Current password").fill(process.env.E2E_NEWBIE_PASSWORD!);
  await page.getByLabel("New password", { exact: true }).fill(newPassword);
  await page.getByLabel("Repeat the new password").fill(newPassword);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("heading", { name: "My List" })).toBeVisible();
  await g.assertClean();
});

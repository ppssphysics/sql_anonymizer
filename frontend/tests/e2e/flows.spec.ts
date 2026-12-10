import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { guard, logIn } from "./helpers";

const SAMPLE = fileURLToPath(new URL("../../../samples/test_script.sql", import.meta.url));

test("anonymize an uploaded script, download the mapping, restore an edited AI answer", async ({ page }, testInfo) => {
  const g = await guard(page, testInfo);
  await logIn(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Anonymize a T-SQL script" })).toBeVisible();

  await page.setInputFiles("#sql_file", SAMPLE);
  await expect(page.getByLabel("T-SQL script")).toHaveValue(/usp_MonthlyRevenue/); // preview
  await page.getByRole("button", { name: "Anonymize" }).click();
  await expect(page.getByText("Leak check passed")).toBeVisible();

  const anonymized = await page.getByLabel("Anonymized SQL").inputValue();
  expect(anonymized).not.toMatch(/usp_MonthlyRevenue|Customers|Zürich/);
  expect(anonymized).toContain("proc_0001");
  // the input collapsed, showing the line count
  await expect(page.locator("details.sql-input")).not.toHaveAttribute("open", "");
  await expect(page.getByText("(39 lines)")).toBeVisible();

  const [mappingDl] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Download mapping (.json)" }).click(),
  ]);
  expect(mappingDl.suggestedFilename()).toMatch(/^mapping_[0-9a-f]{8}_\d{8}-\d{4}\.json$/);
  const mapping = JSON.parse(readFileSync(await mappingDl.path(), "utf8"));
  expect(mapping.format).toBe("sqlanon-mapping");

  const [sqlDl] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Download .sql" }).click()]);
  expect(readFileSync(await sqlDl.path(), "utf8")).toBe(anonymized);

  // The "AI" renames an alias and mangles one placeholder.
  const aiAnswer = anonymized.replace("CREATE OR ALTER", "-- optimized\nCREATE OR ALTER").replace("col_0008,", "col_008,");
  await page.getByRole("link", { name: "2. De-anonymize" }).click();
  await expect(page.getByRole("heading", { name: /De-anonymize/ })).toBeVisible();
  const jobOption = page.locator("#mapping_job option").nth(1);
  await expect(jobOption).toHaveText(/CREATE OR ALTER PROCEDURE/);
  await page.selectOption("#mapping_job", { index: 1 });
  await page.getByLabel("SQL returned by the AI").fill(aiAnswer);
  await page.getByRole("button", { name: "Restore names" }).click();

  const restored = page.getByLabel("Restored SQL");
  await expect(restored).toHaveValue(/Reporting\.usp_MonthlyRevenue/);
  await expect(restored).toHaveValue(/N'Zürich'/);
  const report = page.getByRole("complementary", { name: "Report" });
  await expect(report.getByRole("alert")).toContainText("1 near-miss placeholder");
  await expect(report.getByRole("alert")).toContainText("col_008");
  await expect(report).toContainText("Comments added by the AI (1)");

  const [restoredDl] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Download .sql" }).click()]);
  expect(restoredDl.suggestedFilename()).toMatch(/^restored_[0-9a-f]{8}\.sql$/);
  expect(readFileSync(await restoredDl.path(), "utf8")).toBe(await restored.inputValue());

  await g.assertClean();
});

test("a UTF-16 file is decoded by the server and shown in the script box", async ({ page }, testInfo) => {
  const g = await guard(page, testInfo);
  await logIn(page);
  await page.goto("/");
  const buffer = Buffer.concat([Buffer.from([0xff, 0xfe]), Buffer.from("SELECT Größe FROM dbo.Lager\r\n", "utf16le")]);
  await page.setInputFiles("#sql_file", { name: "u16.sql", mimeType: "application/sql", buffer });
  await page.getByRole("button", { name: "Anonymize" }).click();
  await expect(page.getByText(/Input: UTF-16 LE \(BOM\)/)).toBeVisible();
  await page.locator("details.sql-input > summary").click();
  // (textareas always report line breaks as \n, whatever the file used)
  await expect(page.getByLabel("T-SQL script")).toHaveValue("SELECT Größe FROM dbo.Lager\n");
  await g.assertClean();
});

test("an oversized upload gets a clear error", async ({ page }, testInfo) => {
  const g = await guard(page, testInfo);
  await logIn(page);
  await page.goto("/");
  const buffer = Buffer.alloc(11 * 1024 * 1024, "x");
  await page.setInputFiles("#sql_file", { name: "huge.sql", mimeType: "application/sql", buffer });
  await page.getByRole("button", { name: "Anonymize" }).click();
  // (scoped to our banner: Next.js adds its own hidden role="alert" route announcer)
  await expect(page.locator(".banner.red")).toHaveText("The upload is too large (limit 10 MB).");
  await g.assertClean();
});

test("copy with AI instructions puts the prompt and the SQL on the clipboard", async ({ page, context }, testInfo) => {
  const g = await guard(page, testInfo);
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await logIn(page);
  await page.goto("/");
  await page.getByLabel("T-SQL script").fill("SELECT o.Total FROM dbo.Orders o WHERE o.Region = 'EMEA'");
  await page.getByRole("button", { name: "Anonymize" }).click();
  await page.getByRole("button", { name: "Copy with AI instructions" }).click();
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
  const clip = await page.evaluate(() => navigator.clipboard.readText());
  expect(clip).toContain("You are optimizing a Microsoft SQL Server");
  expect(clip).toContain("SELECT a_0001.col_0001 FROM dbo.obj_0001 a_0001 WHERE a_0001.col_0002 = 'str_0001'");
  expect(clip).not.toContain("EMEA");
  await g.assertClean();
});

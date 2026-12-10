import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { editorText, guard, logIn, newJob } from "./helpers";

const SAMPLE = fileURLToPath(new URL("../../../samples/test_script.sql", import.meta.url));

test("anonymize an uploaded script, download the mapping, restore an edited AI answer", async ({ page }, testInfo) => {
  const g = await guard(page, testInfo);
  await logIn(page);
  await expect(page.getByRole("heading", { name: "My List" })).toBeVisible(); // the landing page
  await newJob(page, "Monthly revenue procedure", { reference: "INC-E2E", target: "SalesDB on PRD-SQL01" });
  await expect(page.getByRole("heading", { name: "Anonymize a script" })).toBeVisible();
  await expect(page.getByText("Monthly revenue procedure")).toBeVisible(); // job banner

  await page.setInputFiles("#sql_file", SAMPLE);
  await expect.poll(() => editorText(page, "T-SQL script")).toContain("usp_MonthlyRevenue"); // preview
  await expect(page.getByText(/test_script\.sql · .* · decoded on the server/)).toBeVisible();
  await page.getByRole("button", { name: "Anonymize", exact: true }).click();
  await expect(page.getByText("Leak check passed")).toBeVisible();

  const [sqlDl] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: ".sql" }).click()]);
  const anonymized = readFileSync(await sqlDl.path(), "utf8");
  expect(anonymized).not.toMatch(/usp_MonthlyRevenue|Customers|Zürich/);
  expect(anonymized).toContain("proc_0001");
  expect(anonymized.startsWith(await editorText(page, "Anonymized SQL"))).toBe(true);

  // hovering a placeholder shows the real name
  await page.getByLabel("Anonymized SQL", { exact: true }).locator(".ph-routine", { hasText: "proc_0001" }).hover();
  await expect(page.locator(".cm-tooltip")).toContainText("usp_MonthlyRevenue");

  const [mappingDl] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Download mapping (.json)" }).click(),
  ]);
  expect(mappingDl.suggestedFilename()).toMatch(/^mapping_[0-9a-f]{8}_\d{8}-\d{4}\.json$/);
  expect(JSON.parse(readFileSync(await mappingDl.path(), "utf8")).format).toBe("sqlanon-mapping");

  // The "AI" adds a comment and mangles one placeholder.
  const aiAnswer = anonymized.replace("CREATE OR ALTER", "-- optimized\nCREATE OR ALTER").replace("col_0008,", "col_008,");
  await page.getByRole("link", { name: "Restore the AI's answer" }).click(); // next step, same job
  await expect(page.getByRole("heading", { name: "Restore the real names" })).toBeVisible();
  // the job's mapping is preselected
  await expect(page.getByRole("radio", { name: /CREATE OR ALTER PROCEDURE/ }).first()).toHaveAttribute("aria-checked", "true");
  await page.getByLabel("SQL returned by the AI", { exact: true }).fill(aiAnswer);
  await page.getByRole("button", { name: "Restore names" }).click();

  await expect.poll(() => editorText(page, "Restored SQL")).toContain("Reporting.usp_MonthlyRevenue");
  await expect(page.getByText("1 near-miss placeholder: not restored")).toBeVisible();
  await expect(page.getByText("1 AI comment", { exact: true })).toBeVisible();
  await expect(page.getByLabel("SQL returned by the AI", { exact: true }).locator(".cm-near-miss")).toHaveText("col_008");

  const [restoredDl] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Download .sql" }).click()]);
  expect(restoredDl.suggestedFilename()).toMatch(/^restored_[0-9a-f]{8}\.sql$/);
  const restored = readFileSync(await restoredDl.path(), "utf8");
  expect(restored).toContain("N'Zürich'");
  expect(restored).toContain("OPTION (RECOMPILE);\nEND;");
  expect(restored.startsWith(await editorText(page, "Restored SQL"))).toBe(true);

  // My List shows the job with its details and status
  await page.getByRole("link", { name: "My List" }).click();
  const row = page.locator("table.jobs tr", { hasText: "Monthly revenue procedure" }).first();
  await expect(row).toContainText("INC-E2E");
  await expect(row).toContainText("SalesDB on PRD-SQL01");
  await expect(row).toContainText("Needs review");
  await expect(row).toContainText("1 restore");

  await g.assertClean();
});

test("a UTF-16 file is decoded by the server and shown in the script editor", async ({ page }, testInfo) => {
  const g = await guard(page, testInfo);
  await logIn(page);
  await newJob(page, "UTF-16 upload");
  const buffer = Buffer.concat([Buffer.from([0xff, 0xfe]), Buffer.from("SELECT Größe FROM dbo.Lager\r\n", "utf16le")]);
  await page.setInputFiles("#sql_file", { name: "u16.sql", mimeType: "application/sql", buffer });
  await page.getByRole("button", { name: "Anonymize", exact: true }).click();
  await expect(page.getByText("Input: UTF-16 LE (BOM)")).toBeVisible();
  await expect.poll(() => editorText(page, "T-SQL script")).toBe("SELECT Größe FROM dbo.Lager\n");
  await g.assertClean();
});

test("an oversized upload gets a clear error", async ({ page }, testInfo) => {
  const g = await guard(page, testInfo);
  await logIn(page);
  await newJob(page, "Oversized upload");
  const buffer = Buffer.alloc(11 * 1024 * 1024, "x");
  await page.setInputFiles("#sql_file", { name: "huge.sql", mimeType: "application/sql", buffer });
  await page.getByRole("button", { name: "Anonymize", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "too large" })).toContainText("The upload is too large (limit 10 MB).");
  await g.assertClean();
});

test("copy with AI instructions puts the prompt and the SQL on the clipboard", async ({ page, context }, testInfo) => {
  const g = await guard(page, testInfo);
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await logIn(page);
  await newJob(page, "Clipboard");
  await page.getByLabel("T-SQL script", { exact: true }).fill("SELECT o.Total FROM dbo.Orders o WHERE o.Region = 'EMEA'");
  await page.keyboard.press("ControlOrMeta+Enter"); // keyboard shortcut
  await expect(page.getByText("Leak check passed")).toBeVisible();
  await page.getByRole("button", { name: "Copy with AI instructions" }).click();
  await expect(page.getByText("Copied with instructions: paste it into your AI")).toBeVisible();
  const clip = await page.evaluate(() => navigator.clipboard.readText());
  expect(clip).toContain("You are optimizing a Microsoft SQL Server");
  expect(clip).toContain("SELECT a_0001.col_0001 FROM dbo.obj_0001 a_0001 WHERE a_0001.col_0002 = 'str_0001'");
  expect(clip).not.toContain("EMEA");
  await g.assertClean();
});

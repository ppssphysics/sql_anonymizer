// Fails when lib/api-types.ts is not what openapi-typescript generates from openapi.json.
// (The backend test suite separately fails when openapi.json is not the API's current schema.)
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "api-types-"));
try {
  const out = join(dir, "api-types.ts");
  execFileSync("npx", ["openapi-typescript", "./openapi.json", "-o", out], { stdio: "ignore" });
  if (readFileSync(out, "utf8") !== readFileSync("lib/api-types.ts", "utf8")) {
    console.error("lib/api-types.ts is out of date. Run: npm run gen:api");
    process.exit(1);
  }
  console.log("lib/api-types.ts is up to date.");
} finally {
  rmSync(dir, { recursive: true, force: true });
}

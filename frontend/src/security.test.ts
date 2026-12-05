import { readFile, readdir } from "node:fs/promises";
import { extname, join } from "node:path";
import { describe, expect, it } from "vitest";

async function sourceFiles(directory: string): Promise<string[]> {
  const output: string[] = [];
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) {
      if (entry.name !== "test" && entry.name !== "__tests__") {
        output.push(...(await sourceFiles(path)));
      }
    } else if (
      [".ts", ".tsx", ".html"].includes(extname(path)) &&
      !entry.name.includes(".test.")
    ) {
      output.push(path);
    }
  }
  return output;
}

describe("frontend security baseline", () => {
  it("contains no raw HTML sink, browser token storage, inline script, or secret Vite variable", async () => {
    const files = await sourceFiles(join(process.cwd(), "src"));
    const violations: string[] = [];
    for (const file of files) {
      const text = await readFile(file, "utf8");
      if (/dangerouslySetInnerHTML/.test(text)) violations.push(`${file}: unsafe HTML sink`);
      if (/\b(?:localStorage|sessionStorage)\b/.test(text)) violations.push(`${file}: persistent browser storage`);
      if (/<script(?![^>]*\bsrc=)[^>]*>/i.test(text)) violations.push(`${file}: inline script`);
      if (/import\.meta\.env\.VITE_(?:GEMINI|AWS|JWT|TOKEN|SECRET|PAT|GITHUB)/i.test(text)) {
        violations.push(`${file}: secret Vite variable`);
      }
    }
    expect(violations).toEqual([]);
  });

  it("keeps all Vite entry assets external and self-hosted", async () => {
    const html = await readFile(join(process.cwd(), "index.html"), "utf8");
    expect(html).toMatch(/<script[^>]+src="\/src\/main\.tsx"/);
    expect(html).not.toMatch(/<script(?![^>]*\bsrc=)[^>]*>/i);
    expect(html).not.toMatch(/https:\/\/(?:fonts\.googleapis\.com|fonts\.gstatic\.com|cdn\.)/i);
  });
});

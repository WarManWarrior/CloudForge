import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const stylesheet = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf8");
const tailwindConfig = readFileSync(resolve(process.cwd(), "tailwind.config.ts"), "utf8");

describe("dark-only theme contract", () => {
  it("pins the document and native controls to the dark color scheme", () => {
    expect(stylesheet).toMatch(/color-scheme:\s*dark\s*;/);
    expect(stylesheet).not.toMatch(/prefers-color-scheme\s*:\s*light/i);
    expect(stylesheet).not.toMatch(/\.theme-light\b|\.light-theme\b|\[data-theme=["']light["']\]/i);
  });

  it("uses dark canvas and surface tokens without light-mode fallbacks", () => {
    expect(stylesheet).toMatch(/--canvas:\s*#0b0f14\s*;/i);
    expect(stylesheet).toMatch(/--surface:\s*#121820\s*;/i);
    expect(stylesheet).toMatch(/--surface-2:\s*#171f27\s*;/i);
    expect(stylesheet).not.toMatch(/(?:background|background-color)\s*:\s*(?:white|#fff(?:fff)?)(?:\s|;|!)/i);
    expect(tailwindConfig).toMatch(/canvas:\s*["']#0b0f14["']/i);
    expect(tailwindConfig).toMatch(/surface:\s*["']#121820["']/i);
    expect(tailwindConfig).not.toMatch(/(?:white|gray-50|slate-50|zinc-50|stone-50)\s*:/i);
  });

  it("keeps the predictive autoscaler panel on dark tokens", () => {
    const start = stylesheet.indexOf("Predictive autoscaler panel");
    expect(start).toBeGreaterThan(-1);
    const block = stylesheet.slice(start);
    expect(block).toMatch(/\.autoscaler-card\s*\{/);
    expect(block).toMatch(/var\(--surface-2\)/);
    expect(block).not.toMatch(/(?:background|background-color)\s*:\s*(?:white|#fff(?:fff)?)\b/i);
  });
});

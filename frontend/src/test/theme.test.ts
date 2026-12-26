import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const stylesheet = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf8");
const root = stylesheet.slice(stylesheet.indexOf(":root {"), stylesheet.indexOf("}", stylesheet.indexOf(":root {")));

function token(name: string): string {
  const value = root.match(new RegExp(`--${name}:\\s*(#[0-9a-f]{6});`, "i"))?.[1];
  if (!value) throw new Error(`Missing colour token --${name}`);
  return value;
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((start) => {
    const channel = parseInt(hex.slice(start, start + 2), 16) / 255;
    return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
}

describe("theme", () => {
  it("is a dark theme with no second colour scheme", () => {
    expect(root).toMatch(/color-scheme:\s*dark;/);
    expect(stylesheet).not.toMatch(/prefers-color-scheme/);
  });

  it.each([
    ["ink", "surface-3"], ["body", "surface-3"], ["muted", "surface-3"], ["muted-2", "surface-3"],
    ["link", "link-soft"], ["amber", "amber-soft"], ["danger", "danger-soft"], ["live", "live-soft"],
    ["ok", "ok-soft"], ["on-accent", "accent"], ["on-accent", "accent-active"], ["link", "surface-3"],
  ])("keeps --%s readable on --%s", (text, background) => {
    expect(contrast(token(text), token(background))).toBeGreaterThanOrEqual(4.5);
  });

  it("uses only defined tokens and no text under 12px", () => {
    const used = new Set([...stylesheet.matchAll(/var\((--[\w-]+)\)/g)].map((match) => match[1]));
    expect([...used].filter((name) => !stylesheet.includes(`${name}:`))).toEqual([]);
    const sizes = [...stylesheet.matchAll(/font-size:\s*([\d.]+)px/g)].map((match) => Number(match[1]));
    expect(Math.min(...sizes)).toBeGreaterThanOrEqual(12);
  });
});

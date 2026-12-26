import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";
import { dollars, monthlyCost, prices } from "./cost";

it("uses the same prices as the deployment estimate", () => {
  const compiler = readFileSync(
    resolve(process.cwd(), "../src/cloudforge/deploy/terraform_compiler.py"),
    "utf8",
  );
  for (const [name, value] of Object.entries(prices)) {
    expect(Number(compiler.match(new RegExp(`^_${name} = ([\\d.]+)$`, "m"))?.[1]), name).toBe(value);
  }
});

it("adds up to the bundled benchmark's dry-run cost", () => {
  expect(dollars(monthlyCost(256, 512, 1).total)).toBe("$35.48");
  const larger = monthlyCost(1024, 2048, 3);
  expect(larger.containers + larger.loadBalancer + larger.publicIps + larger.imagesAndLogs).toBeCloseTo(larger.total);
});

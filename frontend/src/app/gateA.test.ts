import { expect, it } from "vitest";
import { gateAFailureReason } from "./gateA";

const base = { status: "failed", attempt_id: "a", valid: true, passed: false, fallback: { cpu: true, memory: true } };

it("blames the p-value, not the correlation, when only the p-value missed", () => {
  const reason = gateAFailureReason({ ...base, rho_cpu: 0.7834, p_value_cpu: 0.07989 });
  expect(reason).toContain("p-value was 0.080");
  expect(reason).not.toContain("0.60");
});

it("blames the correlation when it is below the threshold", () => {
  expect(gateAFailureReason({ ...base, rho_cpu: 0.41, p_value_cpu: 0.01 })).toContain("correlation was 0.41");
});

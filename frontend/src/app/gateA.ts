import type { GateSummary } from "../api/types";

export const GATE_A_MIN_CORRELATION = 0.6;
export const GATE_A_MAX_P_VALUE = 0.05;

/** Says in plain words which part of the Gate A rule was missed. */
export function gateAFailureReason(gateA: NonNullable<GateSummary["gate_a"]>): string {
  const correlation = gateA.rho_cpu.toFixed(2);
  if (gateA.rho_cpu < GATE_A_MIN_CORRELATION) {
    return `The estimates didn't track measured CPU use closely enough: the correlation was ${correlation} and the test requires 0.60.`;
  }
  if (gateA.p_value_cpu >= GATE_A_MAX_P_VALUE) {
    return `The estimates tracked measured CPU use (correlation ${correlation}), but there wasn't enough data to rule out chance: the p-value was ${gateA.p_value_cpu.toFixed(3)} and the test requires less than 0.05.`;
  }
  return "The CPU estimates met the threshold, but another part of the test failed.";
}

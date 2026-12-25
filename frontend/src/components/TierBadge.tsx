import type { BackingService, SupportTier } from "../api/types";
import { StatusBadge } from "./ui";

export const tierLabels: Record<SupportTier, string> = {
  tier1_native: "Tier 1 · native",
  tier2_universal: "Tier 2 · universal/BYOD",
  tier3_phase1_only: "Tier 3 · Phase 1 only",
  phase1_fallback: "Phase 1 fallback",
};

const tierTones: Record<
  SupportTier,
  "success" | "warning" | "simulated" | "danger"
> = {
  tier1_native: "success",
  tier2_universal: "warning",
  tier3_phase1_only: "simulated",
  phase1_fallback: "danger",
};

export function TierBadge({ tier }: { tier?: SupportTier | string | null }) {
  const key = (tier ?? "tier1_native") as SupportTier;
  return <StatusBadge tone={tierTones[key] ?? "neutral"}>{tierLabels[key] ?? key}</StatusBadge>;
}

export function BackingServiceBadges({
  services,
}: {
  services?: BackingService[] | null;
}) {
  if (!services?.length) return null;
  return (
    <span className="badge-row" aria-label="Detected backing services">
      {services.map((service) => (
        <StatusBadge key={service.name} tone="neutral">
          {service.name}:{service.port}
        </StatusBadge>
      ))}
    </span>
  );
}

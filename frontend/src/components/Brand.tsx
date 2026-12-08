import { Link } from "react-router-dom";

export function ForgeMark({ className = "" }: { className?: string }) {
  return (
    <span className={`forge-mark ${className}`} aria-hidden="true">
      <span className="forge-mark-core" />
      <span className="forge-mark-edge" />
    </span>
  );
}

export function Brand({
  to = "/",
  tone = "ink",
  compact = false,
}: {
  to?: string;
  tone?: "ink" | "on-dark" | "admin";
  compact?: boolean;
}) {
  return (
    <Link className={`brand-link brand-${tone}`} to={to} aria-label="CloudForge home">
      <ForgeMark />
      {!compact && (
        <span className="brand-copy">
          <strong>CloudForge</strong>
          <small>BYO-AWS deployment control</small>
        </span>
      )}
    </Link>
  );
}

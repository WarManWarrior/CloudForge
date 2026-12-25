import { Link } from "react-router-dom";

export function Brand({ to = "/" }: { to?: string }) {
  return (
    <Link className="brand-link" to={to} aria-label="CloudForge home">
      <span className="forge-mark" aria-hidden="true"><span className="forge-mark-core" /></span>
      <span className="brand-name" translate="no">CloudForge</span>
    </Link>
  );
}

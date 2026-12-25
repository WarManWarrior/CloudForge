import { Plus, Trash2 } from "lucide-react";
import type { Project } from "../api/types";
import { Button } from "./ui";

export type EgressRule = Project["network_policy_egress_allowlist"][number];
export type EgressRow = { id: string; cidr: string; ports: string; protocol: EgressRule["protocol"] };

const emptyEgressRow = (): EgressRow => ({ id: crypto.randomUUID(), cidr: "", ports: "443", protocol: "TCP" });

export function parseEgressRows(rows: EgressRow[]): { rules: EgressRule[]; error?: string } {
  const rules: EgressRule[] = [];
  for (const row of rows) {
    const cidr = row.cidr.trim();
    if (!cidr) continue;
    if (!/^[0-9a-f.:]+\/\d{1,3}$/i.test(cidr)) {
      return { rules: [], error: `"${cidr}" isn't an IP range. Use a form like 203.0.113.0/24.` };
    }
    const ports = row.ports.split(",").map((port) => Number(port.trim()));
    if (ports.some((port) => !Number.isInteger(port) || port < 1 || port > 65535)) {
      return { rules: [], error: `Ports for ${cidr} must be numbers from 1 to 65535, separated by commas.` };
    }
    rules.push({ cidr, ports, protocol: row.protocol });
  }
  return { rules };
}

export function toEgressRows(rules: EgressRule[]): EgressRow[] {
  return rules.map((rule) => ({
    id: crypto.randomUUID(),
    cidr: rule.cidr,
    ports: rule.ports.join(", "),
    protocol: rule.protocol,
  }));
}

export function EgressEditor({ rows, onChange }: { rows: EgressRow[]; onChange: (rows: EgressRow[]) => void }) {
  const update = (id: string, patch: Partial<EgressRow>) =>
    onChange(rows.map((row) => (row.id === id ? { ...row, ...patch } : row)));
  return (
      <fieldset>
        <legend>Allowed outbound connections</legend>
        <p>
          The generated Kubernetes network policy blocks everything except DNS and the same namespace.
          Add the IP ranges your backend needs to reach. Domain names aren&apos;t supported.
        </p>
        <div className="egress-rows">
          {rows.map((row) => (
            <div className="egress-row" key={row.id}>
              <label>
                <span>IP range</span>
                <input
                  value={row.cidr}
                  spellCheck={false}
                  autoComplete="off"
                  placeholder="203.0.113.0/24"
                  onChange={(event) => update(row.id, { cidr: event.target.value })}
                />
              </label>
              <label>
                <span>Ports</span>
                <input
                  value={row.ports}
                  autoComplete="off"
                  placeholder="443, 5432"
                  onChange={(event) => update(row.id, { ports: event.target.value })}
                />
              </label>
              <label>
                <span>Protocol</span>
                <select
                  value={row.protocol}
                  onChange={(event) => update(row.id, { protocol: event.target.value as EgressRow["protocol"] })}
                >
                  <option>TCP</option>
                  <option>UDP</option>
                </select>
              </label>
              <button
                className="icon-button"
                type="button"
                aria-label={`Remove rule ${row.cidr || "without an IP range"}`}
                onClick={() => onChange(rows.filter((item) => item.id !== row.id))}
              >
                <Trash2 size={16} aria-hidden="true" />
              </button>
            </div>
          ))}
          <div>
            <Button
              type="button"
              variant="secondary"
              className="button-small"
              disabled={rows.length >= 64}
              onClick={() => onChange([...rows, emptyEgressRow()])}
            >
              <Plus size={14} aria-hidden="true" /> Add IP range
            </Button>
          </div>
        </div>
      </fieldset>
  );
}

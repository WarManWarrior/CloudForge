export type EnvRow = { id: string; key: string; value: string };

export function emptyRow(): EnvRow {
  return { id: crypto.randomUUID(), key: "", value: "" };
}

export function envObject(rows: EnvRow[]): { value?: Record<string, string>; error?: string } {
  const value: Record<string, string> = {};
  for (const row of rows) {
    const key = row.key.trim();
    if (!key && !row.value) continue;
    if (!/^[A-Za-z_][A-Za-z0-9_]{0,63}$/.test(key)) {
      return { error: `"${key || "empty"}" is not a valid environment variable name.` };
    }
    if (key === "PORT") return { error: "PORT is managed by CloudForge and cannot be overridden." };
    if (key in value) return { error: `Duplicate environment variable: ${key}` };
    value[key] = row.value;
  }
  return { value };
}

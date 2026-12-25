const frameworkNames: Record<string, string> = { fastapi: "FastAPI", flask: "Flask", express: "Express" };

export function frameworkLabel(framework: string | null | undefined, fallback: string): string {
  if (!framework) return fallback;
  return frameworkNames[framework.toLowerCase()] ?? framework;
}

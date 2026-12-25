const range = (from: number, to: number, step: number) =>
  Array.from({ length: (to - from) / step + 1 }, (_, index) => from + index * step);

/**
 * CPU units to the memory (MiB) Fargate allows with them. Must match
 * FARGATE_MEMORY_MIB in src/cloudforge/deploy/terraform_compiler.py, which
 * swaps an unknown pair for its default instead of rejecting it.
 */
export const fargateMemory: Record<number, number[]> = {
  256: [512, 1024, 2048],
  512: range(1024, 4096, 1024),
  1024: range(2048, 8192, 1024),
  2048: range(4096, 16384, 1024),
  4096: range(8192, 30720, 1024),
  8192: range(16384, 61440, 4096),
  16384: range(32768, 122880, 8192),
};

export const cpuOptions = Object.keys(fargateMemory).map(Number);

export function cpuLabel(cpu: number): string {
  return `${cpu / 1024} vCPU`;
}

export function memoryLabel(memory: number): string {
  return memory < 1024 ? `${memory} MiB` : `${memory / 1024} GiB`;
}

/** Keep the chosen memory when the new CPU allows it, else take the smallest. */
export function memoryFor(cpu: number, memory: number): number {
  const allowed = fargateMemory[cpu] ?? [];
  return allowed.includes(memory) ? memory : (allowed[0] ?? memory);
}

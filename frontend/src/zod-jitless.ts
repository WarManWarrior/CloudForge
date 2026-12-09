/**
 * Zod v4 feature-detects `new Function` (to decide whether to JIT schemas).
 * A strict `script-src 'self'` CSP blocks that probe and reports a
 * `securitypolicyviolation` even though Zod catches the error. Configure the
 * global Zod config before schemas are used so the probe never runs.
 *
 * Zod captures `globalThis.__zod_globalConfig` by reference at module load, so
 * this module must mutate the existing object instead of replacing it.
 */
type ZodGlobal = typeof globalThis & { __zod_globalConfig?: Record<string, unknown> };

const target = globalThis as ZodGlobal;
target.__zod_globalConfig ??= {};
target.__zod_globalConfig.jitless = true;

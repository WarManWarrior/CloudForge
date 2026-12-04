# Sprint 1 Validation Report — Layer 0: AST-to-Cost Spike

- **Gate Producer:** `ml-calibration`
- **Attempt ID:** `20261204T072257Z-cycle1-7cf2d8c`
- **Git Commit:** `7cf2d8ce6dacba30c115eefee81f8679e69f68f2`
- **Analyzer / Scorer Version:** `2` / `2`
- **Protocol Version:** `sprint1-layer0-v2`
- **Manifest SHA-256:** `4d7fd26bbbfd2136f0f4875436cb65becd79510c11ef06aedfb84990f5febbcf`
- **Corpus Sources SHA-256:** `5cf20f11781dff02c4225d8cf6db0e4e4103c65501789faabdfd3b6f01c5d221`
- **Static Routes SHA-256:** `d4acfe1f4dda45521fa04567fa90e0aecd9779fca46e8d9cd4b3b76ac0b58dff`
- **Raw Measurements SHA-256:** `22063c8a6cbb45fbe64fae45174b60d1864265d0934f2fb8428247eb0800b1e7`
- **Repetitions per Route:** `5`
- **Verdict:** **FAIL** (VALID)

## 1. Pooled Spearman Gate

Routes: `20` (expected 20; 10 per framework).

| Metric | Value | Threshold | Status |
|---|---|---|---|
| CPU Spearman `rho` | `0.7834` | `>= 0.60` | PASS |
| CPU bootstrap 95% CI | `[0.4957, 0.9188]` | reported | FRAGILE |
| CPU one-sided p (`H0: rho <= 0.60`) | `0.079892` | `< 0.05` | FAIL |
| CPU p (`rho = 0`, diagnostic) | `4.40163e-05` | N/A | Diagnostic |
| Memory Spearman `rho` (diagnostic) | `0.4912` | N/A | Diagnostic |
| Memory one-sided p (diagnostic) | `0.682332` | N/A | Diagnostic |
| Fallback | CPU=`True` Memory=`True` | per-dimension | fallback required |

## 2. Per-Framework Diagnostics

| Framework | N | CPU `rho` | CPU 95% CI | CPU p (threshold) | Memory `rho` (diag) |
|---|---:|---:|---|---:|---:|
| `fastapi` | 10 | `0.7632` | `[0.2468, 0.9755]` | `0.194181` | `0.4995` |
| `express` | 10 | `0.8924` | `[0.5670, 0.9905]` | `0.030497` | `0.4343` |

## 3. Per-Route Static vs. Empirical Measurements

| Route ID | Tier | Static CPU score (unitless) | `w_cpu_static` (s/req) | Median CPU (ms/req) | CV | Errors | Throttle | p95 (ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `fastapi:GET:/health` | trivial | 1.00 | 0.00050000 | 0.5981 | 0.018 | 0 | 0.00% | 1.46 |
| `fastapi:GET:/static-info` | trivial | 1.00 | 0.00050000 | 0.6061 | 0.010 | 0 | 0.00% | 1.48 |
| `fastapi:POST:/echo-validate` | light | 1.00 | 0.00050000 | 0.6401 | 0.041 | 0 | 0.00% | 1.53 |
| `fastapi:GET:/json-transform-sm` | light | 3.70 | 0.00185000 | 0.6015 | 0.008 | 0 | 0.00% | 1.40 |
| `fastapi:GET:/json-matrix-md` | medium | 7.20 | 0.00360000 | 0.7654 | 0.012 | 0 | 0.00% | 1.86 |
| `fastapi:GET:/json-matrix-lg` | medium | 7.20 | 0.00360000 | 1.5407 | 0.005 | 0 | 0.00% | 3.52 |
| `fastapi:GET:/crypto-hash-light` | medium | 6.00 | 0.00300000 | 0.7118 | 0.009 | 0 | 0.00% | 1.72 |
| `fastapi:GET:/crypto-pbkdf2-heavy` | heavy_cpu | 10.00 | 0.00500000 | 3.5820 | 0.008 | 0 | 0.00% | 4.69 |
| `fastapi:GET:/buffer-alloc-md` | heavy_mem | 3.00 | 0.00150000 | 0.7715 | 0.015 | 0 | 0.00% | 1.93 |
| `fastapi:GET:/buffer-alloc-lg` | heavy_mem | 5.70 | 0.00285000 | 1.4495 | 0.013 | 0 | 0.00% | 3.38 |
| `express:GET:/health` | trivial | 0.45 | 0.00022500 | 0.1993 | 0.025 | 0 | 0.00% | 0.64 |
| `express:GET:/static-info` | trivial | 0.45 | 0.00022500 | 0.2011 | 0.018 | 0 | 0.00% | 0.65 |
| `express:POST:/echo-validate` | light | 0.45 | 0.00022500 | 0.2540 | 0.016 | 0 | 0.00% | 0.77 |
| `express:GET:/json-transform-sm` | light | 1.80 | 0.00090000 | 0.2070 | 0.009 | 0 | 0.00% | 0.66 |
| `express:GET:/json-matrix-md` | medium | 3.55 | 0.00177500 | 0.2253 | 0.011 | 0 | 0.00% | 0.70 |
| `express:GET:/json-matrix-lg` | medium | 3.55 | 0.00177500 | 0.4158 | 0.010 | 0 | 0.00% | 1.09 |
| `express:GET:/crypto-hash-light` | medium | 4.45 | 0.00222500 | 0.5850 | 0.010 | 0 | 0.00% | 2.08 |
| `express:GET:/crypto-pbkdf2-heavy` | heavy_cpu | 9.45 | 0.00472500 | 3.1692 | 0.020 | 0 | 0.00% | 7.09 |
| `express:GET:/buffer-alloc-md` | heavy_mem | 3.95 | 0.00197500 | 1.0684 | 0.029 | 0 | 0.00% | 3.12 |
| `express:GET:/buffer-alloc-lg` | heavy_mem | 5.30 | 0.00265000 | 3.3862 | 0.012 | 0 | 0.00% | 7.23 |

# Sprint 1 Validation Report — Layer 0: AST-to-Cost Spike

- **Gate Producer:** `ml-calibration`
- **Protocol Version:** `sprint1-layer0-holdout-v1`
- **Corpus Hash:** `de3f85c1533f8831fd8cd18f9a69099941a44ea9eef6dfdba134f685477c4d63`
- **Verdict:** **PASS**

## 1. Pooled Spearman Gate (N = 20)

| Metric | Value | Threshold | Status |
|---|---|---|---|
| CPU Spearman `rho` | `0.6518` | `>= 0.60` | PASS |
| CPU `p`-value (two-sided) | `0.00184528` | `< 0.05` | PASS |
| Memory Spearman `rho` (diagnostic) | `0.1761` | N/A | Diagnostic |
| Memory `p`-value (diagnostic) | `0.457636` | N/A | Diagnostic |

## 2. Per-Framework Diagnostic Correlation

| Framework | N | CPU `rho` | CPU `p` | Memory `rho` (diag) | Memory `p` (diag) |
|---|---|---|---|---|---|
| `fastapi` | 10 | `0.8247` | `0.00332334` | `0.2048` | `0.570252` |
| `express` | 10 | `0.6074` | `0.0625282` | `-0.3865` | `0.269972` |

## 3. Per-Route Static vs. Empirical Measurements

| Route ID | Tier | Static CPU | Empirical CPU (ms/req) | Static Mem | Empirical Mem (B·s/req) | Reqs | Errors | p95 (ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `fastapi:GET:/health` | trivial | 1.00 | 0.6855 | 3.00 | 496.5 | 15826 | 0 | 3.79 |
| `fastapi:GET:/version` | trivial | 1.00 | 0.6839 | 3.00 | 297.8 | 15702 | 0 | 3.38 |
| `fastapi:POST:/user-normalize` | light | 1.00 | 0.3653 | 3.00 | 250.1 | 28072 | 28072 | 2.12 |
| `fastapi:GET:/csv-format` | light | 3.70 | 0.7247 | 3.50 | 490.9 | 14833 | 0 | 3.71 |
| `fastapi:GET:/fibonacci-iter` | medium | 2.50 | 0.7620 | 3.00 | 498.1 | 14076 | 0 | 3.93 |
| `fastapi:GET:/prime-sieve` | medium | 7.20 | 1.0120 | 5.50 | 342.4 | 10238 | 0 | 4.81 |
| `fastapi:GET:/hmac-sign` | medium | 3.00 | 1.2372 | 3.00 | 674.8 | 8387 | 0 | 6.41 |
| `fastapi:GET:/scrypt-derive` | heavy_cpu | 10.00 | 9.9713 | 3.00 | 89465.5 | 2017 | 0 | 55.75 |
| `fastapi:GET:/chunk-concat-md` | heavy_mem | 3.00 | 0.8258 | 5.00 | 3830.7 | 12755 | 0 | 4.38 |
| `fastapi:GET:/chunk-concat-lg` | heavy_mem | 4.20 | 1.0333 | 7.50 | 9150.2 | 9930 | 0 | 5.19 |
| `express:GET:/health` | trivial | 0.45 | 0.3221 | 3.00 | 3009.7 | 31651 | 0 | 2.14 |
| `express:GET:/version` | trivial | 0.45 | 0.2943 | 3.00 | 3083.2 | 34176 | 0 | 1.86 |
| `express:POST:/user-normalize` | light | 0.45 | 0.3081 | 3.00 | 3170.1 | 34981 | 0 | 1.74 |
| `express:GET:/csv-format` | light | 1.80 | 0.2667 | 3.50 | 2711.2 | 38181 | 0 | 1.63 |
| `express:GET:/fibonacci-iter` | medium | 1.20 | 0.2665 | 3.00 | 2977.8 | 37430 | 0 | 1.67 |
| `express:GET:/prime-sieve` | medium | 3.55 | 0.2630 | 5.50 | 2710.0 | 39017 | 0 | 1.63 |
| `express:GET:/hmac-sign` | medium | 4.45 | 1.1543 | 5.00 | 11072.4 | 9683 | 0 | 7.63 |
| `express:GET:/scrypt-derive` | heavy_cpu | 9.45 | 8.9168 | 5.00 | 52917.2 | 1167 | 0 | 56.63 |
| `express:GET:/chunk-concat-md` | heavy_mem | 3.95 | 0.3698 | 5.00 | 1049.1 | 35687 | 0 | 2.13 |
| `express:GET:/chunk-concat-lg` | heavy_mem | 4.55 | 0.5111 | 7.50 | 1643.8 | 27309 | 0 | 2.68 |

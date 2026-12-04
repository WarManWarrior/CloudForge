# Sprint 1 Validation Report — Layer 0: AST-to-Cost Spike

- **Gate Producer:** `ml-calibration`
- **Protocol Version:** `sprint1-layer0-v1`
- **Corpus Hash:** `ebc4c88810059532fa4343e137f2f5946f0f7a01bc772b19ba33cb4c8d7c30e5`
- **Verdict:** **FAIL (Fallback Required)**

## 1. Pooled Spearman Gate (N = 20)

| Metric | Value | Threshold | Status |
|---|---|---|---|
| CPU Spearman `rho` | `0.5488` | `>= 0.60` | FAIL |
| CPU `p`-value (two-sided) | `0.0122236` | `< 0.05` | PASS |
| Memory Spearman `rho` (diagnostic) | `0.5904` | N/A | Diagnostic |
| Memory `p`-value (diagnostic) | `0.00613261` | N/A | Diagnostic |

## 2. Per-Framework Diagnostic Correlation

| Framework | N | CPU `rho` | CPU `p` | Memory `rho` (diag) | Memory `p` (diag) |
|---|---|---|---|---|---|
| `fastapi` | 10 | `0.8370` | `0.00252305` | `0.7525` | `0.012017` |
| `express` | 10 | `0.5478` | `0.101196` | `0.5413` | `0.10614` |

## 3. Per-Route Static vs. Empirical Measurements

| Route ID | Tier | Static CPU | Empirical CPU (ms/req) | Static Mem | Empirical Mem (B·s/req) | Reqs | Errors | p95 (ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `fastapi:GET:/health` | trivial | 1.00 | 0.5818 | 3.00 | 540.0 | 18772 | 0 | 2.73 |
| `fastapi:GET:/static-info` | trivial | 1.00 | 0.6768 | 3.00 | 388.6 | 16094 | 0 | 3.77 |
| `fastapi:POST:/echo-validate` | light | 1.00 | 0.7670 | 3.00 | 127.5 | 13541 | 0 | 4.22 |
| `fastapi:GET:/json-transform-sm` | light | 3.70 | 1.1100 | 5.50 | 818.5 | 9671 | 0 | 6.52 |
| `fastapi:GET:/json-matrix-md` | medium | 7.20 | 0.9252 | 3.50 | 543.4 | 11396 | 0 | 5.08 |
| `fastapi:GET:/json-matrix-lg` | medium | 7.20 | 1.7051 | 3.50 | 811.0 | 6032 | 0 | 8.65 |
| `fastapi:GET:/crypto-hash-light` | medium | 6.00 | 0.8288 | 3.00 | 437.9 | 12861 | 0 | 4.39 |
| `fastapi:GET:/crypto-pbkdf2-heavy` | heavy_cpu | 10.00 | 4.3122 | 3.00 | 1771.7 | 4674 | 0 | 36.77 |
| `fastapi:GET:/buffer-alloc-md` | heavy_mem | 3.00 | 0.8823 | 5.00 | 8457.0 | 11879 | 0 | 4.46 |
| `fastapi:GET:/buffer-alloc-lg` | heavy_mem | 5.70 | 1.6537 | 9.50 | 60076.3 | 6210 | 0 | 8.09 |
| `express:GET:/health` | trivial | 1.00 | 0.2542 | 3.00 | 2640.7 | 39165 | 0 | 1.62 |
| `express:GET:/static-info` | trivial | 1.00 | 0.2613 | 3.00 | 2738.4 | 38508 | 0 | 1.65 |
| `express:POST:/echo-validate` | light | 1.00 | 0.3069 | 3.00 | 3118.0 | 35116 | 0 | 1.97 |
| `express:GET:/json-transform-sm` | light | 3.70 | 0.2752 | 5.50 | 2893.9 | 37027 | 0 | 1.70 |
| `express:GET:/json-matrix-md` | medium | 7.20 | 0.2849 | 3.50 | 2858.7 | 37042 | 0 | 1.68 |
| `express:GET:/json-matrix-lg` | medium | 7.20 | 0.5054 | 3.50 | 5220.3 | 21912 | 0 | 2.91 |
| `express:GET:/crypto-hash-light` | medium | 6.00 | 0.8433 | 5.00 | 8862.4 | 13555 | 0 | 5.66 |
| `express:GET:/crypto-pbkdf2-heavy` | heavy_cpu | 10.00 | 3.6127 | 3.00 | 26124.9 | 2910 | 0 | 22.78 |
| `express:GET:/buffer-alloc-md` | heavy_mem | 3.00 | 1.2860 | 5.00 | 38385.2 | 9029 | 0 | 8.04 |
| `express:GET:/buffer-alloc-lg` | heavy_mem | 5.70 | 3.9869 | 9.50 | 106187.0 | 2779 | 0 | 23.93 |

# Sprint 1 Attempt Log

Every gate run is immutable. This file records current attempts and the
historical attempts that were retained for transparency.

**Active Cycle 1 attempt:** `20261204T072257Z-cycle1-7cf2d8c` — status `valid_fail`, fallback CPU=`True` Memory=`True`.

| Attempt | Cycle | Commit | Scorer | Rho | p(threshold) | Valid | Verdict | Fallback | Notes |
|---|---:|---|---|---:|---:|---|---|---|---|
| 20261204T064928Z-cycle1-7cf2d8c | 1 | 7cf2d8c | 2 | 0.0000 | 1.000000 | no | FAIL | cpu=False mem=False | express:POST:/echo-validate run-to-run CPU CV exceeds 20% |
| 20261204T072257Z-cycle1-7cf2d8c | 1 | 7cf2d8c | 2 | 0.7834 | 0.079892 | yes | FAIL | cpu=True mem=True | - |

## Historical attempts (retained, not reused)

| Attempt | Commit | Rho | p | HTTP errors | Throttle | Verdict | Note |
|---|---|---:|---:|---:|---|---|---|
| cycle1-retired-scorer | cb0d378 | 0.5488 | 0.012224 | 0 | 96% on fastapi pbkdf2 | FAIL | pre-versioning scorer; not reproducible from HEAD |
| holdout-attempt1-28072-errors | 023c1a1 | 0.6518 | 0.001845 | 28072 | n/a | PASS (gate ignored errors) | /user-normalize returned 422 on every request; overwritten by 1f36390 |
| holdout-attempt2-clean | 1f36390 | 0.6888 | 0.000784 | 0 | n/a | PASS | rerun after k6 payload fix |

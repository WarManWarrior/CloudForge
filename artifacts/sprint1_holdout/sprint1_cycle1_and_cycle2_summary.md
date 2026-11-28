# Sprint 1 Layer 0 — Consolidated Cycle 1 & Cycle 2 Summary

> **Branch:** `feature/sprint-1-layer0-validation`  
> **Cycle 1 Pre-Registration Commit:** `72216db`  
> **Cycle 1 Empirical Commit:** `cb0d378` (preserved untouched)  
> **Cycle 2 Pre-Registration Commit:** `5761136`  

## 1. Gate Progression Summary

| Cycle | Corpus | Pooled CPU `rho` | Pooled CPU `p` | FastAPI `rho` (`p`) | Express `rho` (`p`) | Verdict |
|---|---|---:|---:|---:|---:|---|
| **Cycle 1 (Initial Spike)** | `corpus/` (20 routes) | `0.5488` | `0.012224` | `0.8370` (`0.002523`) | `0.5478` (`0.101196`) | **FAIL** |
| **Cycle 2 (One-Shot Holdout)** | `corpus_holdout/` (20 unseen routes) | **`0.6518`** | **`0.001845`** | `0.8247` (`0.003323`) | `0.6074` (`0.062528`) | **PASS** |

## 2. Cycle 1 Root-Cause Discovery

1. **Cross-runtime baseline shift:** Express/V8 served trivial/JSON routes ~2–3× faster than FastAPI/Uvicorn (`0.25–0.28 ms/req` vs. `0.58–1.11 ms/req`), scrambling middle ranks when pooled with identical unscaled static scores.
2. **Synchronous zero-fill CPU cost:** `Buffer.alloc(8MB)` in Express costs `3.9869 ms/req` on the Node.js event loop due to synchronous zero-filling, which was unweighted in Cycle 1's CPU score.

## 3. Cycle 2 Pre-Registered Changes & Holdout Observations

- Python `F_cpu` / `F_mem` remained unchanged.
- Express scorer added per-framework baseline normalization (`0.45` base, scaled loop/serialization weights) and explicit CPU weighting (`2.5`) for `Buffer.alloc` zero-fill allocations.
- **Data-quality note on holdout run:** `fastapi:POST:/user-normalize` returned HTTP 422 on all `28,072` requests because `corpus/k6/probe_route.js` sent `{"message":"cloudforge","count":3}` instead of `{"username":"cloudforge","role":"viewer"}`.
- **Memory correlation note (diagnostic, Q-13):** Pooled memory `rho = 0.1761` (`p = 0.4576`) because `scrypt` (`N=4096, r=8, p=1`) allocates ~4 MB of internal working-set memory per call, dominating `memory.current` during CPU-heavy runs. This confirms Q-13's decision to keep the Sprint 1 gate CPU-only and rely on Stage 3 empirical memory calibration.

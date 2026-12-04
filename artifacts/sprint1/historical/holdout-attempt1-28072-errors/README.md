# Holdout attempt 1 — 28,072 HTTP errors

Extracted from commit `023c1a1` for transparency. This attempt passed the
original gate at ρ = `0.6518` (`p = 0.001845`) while
`fastapi:POST:/user-normalize` returned HTTP 422 on every request
(`http_error_count = 28072`). The original gate did not consult HTTP errors.

The artifacts were overwritten by commit `1f36390`; this directory preserves
the first attempt unchanged.

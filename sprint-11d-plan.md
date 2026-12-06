# Sprint 11D Plan — Pre-AWS Control-Plane and Nginx Polish

**Status:** Approved; implementation in progress.
**Branch:** `feat/sprint-11d-pre-aws-polish` from `main` at `dc74725` (Sprint 11E merge).
**Goal:** Close the remaining control-plane rate-limit and Nginx edge gaps so the single-node EC2 stack is production-ready.
**Non-goals:** No Redis for CloudForge’s own stack (single-worker SQLite + in-process `RateLimiter`). No Gate A–C evidence, corpus-count, or research-boundary changes.

> **Confirmed decisions:** PR `6/min` burst `3`, simulation `10/min` burst `3`, run polling `120/min` burst `30`, admin `60/min` burst `20`, shared `60s` window; Nginx IP ceilings looser (`10r/m`, `20r/m`, `3r/s`, `1r/s`); static `/nginx-health` with BusyBox `wget --spider`; split `nginx.conf` + `default.conf.template` with `NGINX_ENVSUBST_FILTER=^CLOUDFORGE_DOMAIN$` and `tmpfs: /etc/nginx/conf.d`; 429 body `{"detail": "Too Many Requests", "code": "rate_limited"}` + `Retry-After`; direct `terraform fmt -check -recursive` without pre-formatting.
>
> **Adjustments applied:** `/nginx-health` on a dedicated `127.0.0.1:8081` loopback server, never public; `@rate_limited` uses `add_header ... always`; all `limit_req_zone`/`limit_req_status` remain only in `nginx.conf`’s `http {}`; admin-role authorization runs before the admin rate-limit dependency.

---

## 1. Control-plane buckets

`Settings` adds `pr_rate_limit`/`pr_rate_burst`, `simulation_rate_limit`/`simulation_rate_burst`, `run_poll_rate_limit`/`run_poll_rate_burst`, and `admin_rate_limit`/`admin_rate_burst`.

`RateLimiter` gains optional burst support while preserving the existing sliding-window check. `security.py` adds a reusable `rate_limit(bucket, limit_attr, burst_attr)` dependency keyed by `user["id"]` and a `RateLimitError` that returns the consistent 429 body/header.

Applied to:
- `POST /api/runs/{run_id}/pr`
- `GET /api/runs/{run_id}`
- `/api/admin/*` — `require_admin` first, then the admin bucket
- `POST /api/simulations/holt` in `research_routes.py`

Existing IP middleware buckets for auth/chat/projects remain.

---

## 2. Nginx edge

- `deploy/aws/nginx.conf`: main config only; keep `limit_req_zone` and `limit_req_status 429` in `http {}`; include `/etc/nginx/conf.d/*.conf`.
- `deploy/aws/default.conf.template`: server blocks, `${CLOUDFORGE_DOMAIN}`, rate-limited regex locations, named `@rate_limited`, and a dedicated loopback health server:
  ```nginx
  server {
      listen 127.0.0.1:8081;
      location = /nginx-health { access_log off; return 200 "ok\n"; }
  }
  ```
- `@rate_limited`:
  ```nginx
  default_type "";
  add_header Retry-After 60 always;
  add_header Content-Type application/json always;
  return 429 '{"detail":"Too Many Requests","code":"rate_limited"}';
  ```
  `default_type "";` suppresses Nginx's implicit `Content-Type` so the response carries exactly one JSON content type.
- Replace `location ^~ /api/runs/` with regex-specific locations for `/events`, `/pr`, run GET, and other run reads.
- Compose: `CLOUDFORGE_DOMAIN`, `NGINX_ENVSUBST_FILTER`, template mount, `tmpfs: /etc/nginx/conf.d`, healthcheck to `http://127.0.0.1:8081/nginx-health`.
- `Dockerfile.frontend` copies the template; `.env.example` and `docs/AWS_DEPLOYMENT.md` document the domain and rate limits.

---

## 3. Terraform fmt cleanup

`validate_terraform_fmt` runs `terraform fmt -check -recursive` directly. Formatting-only template tweaks keep generated HCL fmt-clean; `terraform validate`, Helm lint, kubeconform, and IaC unit tests must remain green.

---

## 4. Files

Create: `sprint-11d-plan.md`, `deploy/aws/default.conf.template`, `tests/unit/test_rate_limit_buckets.py`, `tests/unit/test_nginx_config.py`.

Modify: `src/cloudforge/control_plane/settings.py`, `security.py`, `app.py`, `research_routes.py`, `deploy/aws/nginx.conf`, `docker-compose.aws.yml`, `Dockerfile.frontend`, `.env.example`, `docs/AWS_DEPLOYMENT.md`, `src/cloudforge/compiler/iac/validators.py`, `src/cloudforge/compiler/iac/terraform.py` (formatting only), and existing control-plane tests as needed.

---

## 5. Verification

```bash
ruff check src tests
python -m pytest -m unit -q
python -m pytest -m unit -q --cov=cloudforge --cov-report=term-missing --cov-fail-under=75
python -m pytest -m "integration and not docker and not k3d and not node and not iac" -q
python -m cloudforge.cli.corpus --manifest tests/fixtures/repo_corpus/manifest.yaml \
  --out artifacts/sprint11c/corpus_report.json
python -m pytest -q tests/unit/test_research_boundary.py
python scripts/wheel_smoke.py
uv lock --check
python -m pip_audit -r <requirements> --progress-spinner off
bandit -r src -lll -q
python scripts/secret_scan.py
docker compose -f deploy/aws/docker-compose.aws.yml --env-file <temp-env> config -q

cd frontend
npm run typecheck
npm test -- --run
npm run build
npm audit --omit=dev --audit-level=high
```

Additional:

```bash
python -m pytest -q tests/unit/test_rate_limit_buckets.py tests/unit/test_nginx_config.py
terraform fmt -check -recursive <rendered>/infra   # if Terraform installed
terraform -chdir=<rendered>/infra/environments/dev init -backend=false
terraform -chdir=<rendered>/infra/environments/dev validate
```

---

## 6. Risks and rollback

| Risk | Mitigation |
|---|---|
| Nginx + control-plane double-throttling | Nginx IP ceilings are looser; document both layers. |
| `envsubst` clobbering Nginx variables | `NGINX_ENVSUBST_FILTER=^CLOUDFORGE_DOMAIN$`; unit test preserves `$host`/`$remote_addr`/`$proxy_*`. |
| Read-only Nginx cannot write `conf.d` | `tmpfs: /etc/nginx/conf.d`. |
| `^~ /api/runs/` blocks new limits | Regex-specific locations; SSE remains unbucketed. |
| Admin non-admin callers consume bucket | `require_admin` runs before the admin dependency. |
| In-process buckets reset on restart | Accepted for single-worker SQLite stack; no Redis by scope. |
| Terraform formatting changes affect IaC | Formatting only; rerun `terraform validate`, Helm lint, kubeconform, unit tests. |

Rollback is a branch revert; no evidence, schema, corpus-count, or research-boundary changes.

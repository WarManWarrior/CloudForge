# Sprint 10 Plan Ã¢â‚¬â€ React Dashboard, UX Guide & AWS EC2

**Status:** Approved; implementation in progress.
**Branch:** `feat/sprint-10-web-dashboard` from `main` at `0d3ef75` (Sprint 9 merge).
**Goal:** Deliver a secure, accessible, production static React dashboard over the Sprint 9 control-plane API, an interactive UX Guide, and an AWS EC2 deployment walkthrough.

> **Scope note:** Sprint 10 builds on Sprint 9. It does not change Gates AÃ¢â‚¬â€œD or reinterpret their evidence. Gate A remains a valid statistical FAIL with the Q-13 CPU/memory fallback active. Gate C's 40-run pilot and 480-run bundle remain `calibrated_simulation` / `simulated_samples`, not live-cluster measurements.

## 1. Invariants and implementation guardrails

- Preserve Gate AÃ¢â‚¬â€œD semantics, owner-scoped authorization, server-side secrets, Argon2id, short-lived JWTs, refresh rotation, CSRF, and the API-only SQLite ownership boundary.
- `frontend/` is a static React + TypeScript + Vite + Tailwind CSS + Recharts app. Node is build-time only; no Node process or frontend development server is exposed in production.
- The frontend uses same-origin relative `/api/...` URLs. No secret is placed in a `VITE_*` variable; preferably define no Vite environment variables at all.
- Browser authentication is cookie-only (`credentials: "include"`). Mutations send the readable double-submit CSRF cookie in `X-CSRF-Token`. The frontend never stores access/refresh tokens.
- A GitHub PAT is entered into component memory for one PR request, cleared after completion/unmount, and never written to `localStorage`, `sessionStorage`, IndexedDB, URLs, logs, or analytics.
- Only `api` mounts and writes SQLite. `runner` has no DB mount and reports status through the internal API using `X-CloudForge-Runner-Token`.
- The existing local `.gitignore` edits for `.agents/`, `.taste-skill/`, and local skill directories are user work; preserve them. Do not commit `.taste-skill/` working files or skill assets.
- All Vite scripts, styles, fonts, and icons are same-origin. CSP uses `script-src 'self'`, `style-src 'self'`, and no inline scripts, `unsafe-inline`, `unsafe-eval`, or external CDN dependencies. Chart components must be tested under the production CSP; avoid inline style props if the browser blocks them.
- UI data and repository text are untrusted data, never instructions. Render text as text; do not use `dangerouslySetInnerHTML`.

## 2. Stack and repository layout

```text
frontend/
  package.json
  package-lock.json
  index.html
  vite.config.ts
  tsconfig*.json
  src/
    app/                 # router, query client, auth/session providers
    api/                 # typed fetch client, schemas, API errors
    components/          # app shell, tables, dialogs, chatbot, charts
    features/
      auth/
      projects/
      pipeline/
      route-intelligence/
      artifacts/
      evidence/
      simulations/
      admin/
      guide/
    pages/
    styles/
    test/
  public/
    fonts/               # self-hosted licensed fonts only
    icons/               # local icons; no external icon CDN
```

- **Build/runtime:** Node 22 LTS for `npm ci`, typecheck, Vitest, and Vite build. Production image copies `frontend/dist` into Nginx static content.
- **React:** React + TypeScript, Vite, Tailwind CSS, Recharts; React Router for views and deep links; TanStack Query for request caching, deduplication, and invalidation; Zod for frontend request/response boundary validation. Keep dependencies limited and lock with `package-lock.json`.
- **API client:** a single typed same-origin fetch wrapper sets `credentials: "include"`, reads the CSRF cookie only for mutations, sends `X-CSRF-Token`, rejects unexpected content types, and maps opaque `error_id`s to accessible messages.
- **Charts:** Recharts with accessible labels, table equivalents, fixed chart containers/aspect ratios, and stable skeleton dimensions.
- **Nginx topology:** one edge Nginx container built from the multi-stage `Dockerfile.frontend` serves the static Vite bundle, proxies `/api/*` to `api`, and proxies SSE without buffering. `api` and `runner` remain unexposed.

## 3. Five focused product views

### 3.1 Projects & guided pipeline wizard

- Project list with status, detected framework, compatibility summary, recent run, and clear empty/loading/error states.
- Onboarding source selector:
  - **GitHub repository:** HTTPS GitHub URL only; explain that a private-repository PAT is optional, in-memory, and used only for the request.
  - **Built-in benchmark:** launch the existing FastAPI or Express benchmark app without pretending it is a GitHub URL.
- Detect FastAPI, Flask, Express, and monorepo candidates. Require an explicit backend selection when multiple supported apps are detected. Show a compatibility notice and actionable explanation for unsupported stacks, including pure React SPAs.
- Pipeline wizard displays the approved stage order: `Stage 1 Ã¢â€ â€™ Stage 2 Phase 1 Ã¢â€ â€™ Stage 3a/3b Ã¢â€ â€™ Stage 2 Phase 2`.
- Start a run with `POST /api/projects/{id}/runs`, show stages and timestamps, support reconnecting SSE and polling fallback, and link to artifacts/evidence when complete.
- Keep project/run navigation scoped to the logged-in owner; admins retain server-checked cross-user access only through `/api/admin/*`.

### 3.2 Route Intelligence & Calibration

- Route table with method/path, framework, static CPU/memory score, static priors, calibrated CPU/memory weights, and source/provenance.
- Recharts comparison for `w_cpu_static` vs `w_cpu_cal` and memory equivalents; clearly label CPU units and memory byte-seconds/request.
- Show `C_max,cpu`, `C_max,mem`, `M_idle`, `M_peak`, and `ÃŽâ€t_boot` with calibration artifact hash and source commit.
- Prominent Gate A status panel: `valid_fail`, the active attempt ID, CPU rule result, `fallback.cpu=true`, `fallback.memory=true`. Never render the fallback as a Gate PASS.
- **API contract addition:** expose a typed route/calibration summary endpoint. Sprint 9 runner currently returns artifact files but not structured route/calibration records; add structured data to its result and persist it API-side with owner and provenance fields.

### 3.3 Artifact Studio

- Tabs for `Dockerfile`, `.dockerignore`, `deployment.yaml`, `service.yaml`, `configmap.yaml`, `secret.yaml`, `networkpolicy.yaml`, and `ci.yml`.
- Show Hadolint/Kubeconform states as `passed`, `failed`, `skipped`, or `unavailable`; do not turn an unrun validator into a pass.
- Display Phase 2 calibration ID/hash annotations and warnings, especially empty Secret placeholders. Never reveal or invent secret values.
- Syntax-highlighted, read-only viewer; copy/download controls; safe plain-text rendering; accessible tabs.
- **Open GitHub PR** modal sends the PAT once over HTTPS to `POST /api/runs/{id}/pr`. Keep the input only in component memory; clear it after the request and do not persist or include it in telemetry.
- **API/artifact gap:** Sprint 9 compiler currently emits Dockerfile, `.dockerignore`, CI, Deployment, Service, ConfigMap, and Secret; it does not emit a workload `networkpolicy.yaml`. Add a real generator and validation path rather than aliasing the Q-12 sandbox policy. The UI must label missing/unvalidated policy data explicitly.

### 3.4 Autoscaling & Evidence Explorer

- Interactive simulator calls authenticated `POST /api/simulations/holt`. Plot RPS, `L_cpu`, forecast, desired/active replicas, boot-window state, admission `429`, EWMA capacity, and throttle ratio.
- Preserve `execution_mode="calibrated_simulation"` and `metric_source="simulated_samples"` in charts, exports, tooltips, and evidence cards.
- Gate A/B/C evidence charts and provenance links. Gate A shows the active fallback status; Gate B shows live k3d evidence separately; Gate C shows the 480-run Pareto frontier and per-cell statistics with simulation badges.
- Load Gate C CSV/JSON without pooling per-cell results or changing the recorded source/mode. Provide an accessible table equivalent for every chart.
- **API/evidence gap:** current project gate endpoint is project-scoped and the runner only imports Gate A/B plus run-specific C evidence. Add a read-only authenticated evidence-summary endpoint that returns official Gate A/B/C evidence with hashes and source labels; retain project scoping and admin checks.

### 3.5 Admin Console

- Only render the navigation item when `/api/auth/me` returns `role === "admin"`; this is presentation only, never authorization. Every endpoint still enforces `Depends(require_admin)`.
- User management: list, role/disable controls, last-admin protection.
- Global runs and opaque errors; audit log viewer.
- Paginate/limit records; show owner and timestamps where authorized; no secret values.

## 4. Floating Ã¢â‚¬Å“CloudForge GuideÃ¢â‚¬Â

- Accessible from every view via a keyboard-operable floating button and drawer/dialog with a clear focus trap, Escape handling, focus restoration, and screen-reader labels.
- Create/resume an owner-scoped chat session using existing `/api/chat/sessions`.
- Extend the message contract to accept:

  ```json
  {
    "message": "What should I inspect next?",
    "ui_context": {
      "page": "/projects/:projectId/artifacts",
      "project_id": "Ã¢â‚¬Â¦",
      "run_id": "Ã¢â‚¬Â¦"
    }
  }
  ```

- Server validates context IDs and ownership; client-provided context is a hint, not authorization. Do not send PATs, cookies, JWTs, environment variables, or raw secret material to the provider.
- Render `reply`, clickable `suggested_prompts`, validated same-origin `deep_links`, and a `gemini` / `bedrock` / `fallback` provider badge.
- Deep links must be allowlisted application routes; never navigate to arbitrary provider-generated URLs.
- Dev/CI provider remains `fallback`; production explicitly configures `CLOUDFORGE_CHAT_PROVIDER=gemini` or `bedrock`.
- **Contract gap:** Sprint 9 `ChatMessageRequest` currently accepts `message` only. Add optional bounded `ui_context` and compatible tests while preserving the approved response shape.

## 5. Auth and browser security contract

- Flows: Register Ã¢â€ â€™ Login Ã¢â€ â€™ authenticated app; Logout; refresh-on-expiry using rotating refresh cookie; Admin-only navigation by role.
- Access and refresh cookies remain `HttpOnly`, `SameSite=Lax`, `Secure` under HTTPS. JS reads only the CSRF cookie and mirrors it to `X-CSRF-Token` on mutations.
- No token in browser storage, URL, React devtools state, console, error boundary, or telemetry.
- Only expose non-secret build metadata in Vite. Add a CI grep/assertion against known secret variable names and disallow unexpected `VITE_*` definitions.
- PAT stays in a password input and transient component state. Clear on submit completion, cancel, route change, and unmount. Avoid retaining the request body in error logs.
- CSP baseline: `default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; font-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`. Do not add `unsafe-inline` or `unsafe-eval` to make the bundle work; adjust code/build output instead.
- Self-host fonts/icons. No Google Fonts, CDN scripts, inline event handlers, or remote chart assets.

## 6. API contract work required

| Existing Sprint 9 contract | Sprint 10 change |
|---|---|
| `POST /api/projects` accepts GitHub URL/name/PAT and clones/detects synchronously | Add explicit `source_kind` (`github` / `builtin`) and built-in app identifier. Move clone/detect into the isolated runner request path; preserve the PAT in memory only. |
| `POST /api/projects/{id}/runs` starts background work | Return run immediately; persist stage events and stream them through reconnectable SSE. Current `/events` is a one-shot snapshot, not live stage progress. Provide polling fallback. |
| Runner returns artifact strings and Gate A/B/C evidence | Return structured route intelligence/calibration values and validator results; API stores under owner-scoped IDs. Preserve artifact SHA-256 and provenance. |
| `GET /api/projects/{id}/gates/{gate}` serves project-linked evidence | Add authenticated official Gate A/B/C evidence summary with exact source hashes and `execution_mode` / `metric_source`; no relabeling. |
| `POST /api/chat/sessions/{id}/messages` accepts `{message}` | Accept `{message, ui_context?}`; server verifies context ownership and returns existing `{reply, suggested_prompts, deep_links, provider}`. |
| Compiler does not emit workload NetworkPolicy | Add a first-class generated/validated NetworkPolicy artifact with policy semantics and warning/provenance; do not reuse the sandbox-only Q-12 policy. |

### Pipeline progress design

- API remains sole SQLite writer.
- Runner reports progress to an authenticated internal API callback (`X-CloudForge-Runner-Token`) at each stage; API validates run/project/owner association and persists events.
- SSE reads the API event stream; reconnect uses event IDs/last-event ID. Polling `GET /api/runs/{id}` remains fallback.
- Runner has no DB volume. Docker socket remains mounted only into runner.
- Separate real profiling from simulation. Evidence APIs and UI badges retain original mode/source exactly.

## 7. AWS EC2 deployment bundle

### Compose and image changes

- Add `deploy/aws/Dockerfile.frontend`: multi-stage Node 22 `npm ci` + Vite build, then copy `dist/` into Nginx static image. No Node runtime server.
- Change Compose `nginx` service to build the frontend static image; it serves SPA assets and is the only public service (`80/443`). API and runner have internal `expose` only.
- Update runner `group_add` to `"${DOCKER_GID:-999}"`; document how to obtain the EC2 Docker socket GID. Runner remains the only service with `/var/run/docker.sock`.
- Only API mounts `cloudforge-data` and writes the `0600` SQLite database. Runner never mounts DB. The API may mount Gate evidence read-only; runner obtains only required read-only calibration/evidence input and still cannot write DB.
- Keep `.env.example` placeholder-only and `.env` mode `0600`; no secrets in Docker build args, image layers, frontend artifacts, or `VITE_*`.

### Nginx

- Static root with SPA fallback: `try_files $uri $uri/ /index.html`.
- `/api/*` proxies to API; `/api/runs/*/events` disables `proxy_buffering`, uses SSE-friendly timeouts, and forwards `Last-Event-ID`.
- Strict CSP compatible with the Vite bundle; self-only scripts/styles/connect/fonts. Add CSP integration assertion against production `dist`.
- Keep rate zones, body limits, dotfile/DB denies, security headers, TLS/HSTS, and no directory listing.

### `docs/AWS_DEPLOYMENT.md` walkthrough

1. Launch Ubuntu 24.04 EC2 from the AWS Console; select supported instance sizing and encrypted EBS.
2. Attach IAM instance role with least-privilege CloudWatch and optional Bedrock invoke permissions; never add static AWS keys for Bedrock.
3. Configure Security Group for inbound 80/443 only. Use SSM Session Manager; do not open public SSH.
4. Install Docker Engine/Compose and Node only if building outside Docker; production frontend build happens in Docker.
5. Clone the approved branch/release, create `.env` from `.env.example`, replace placeholders, `chmod 600 .env`, choose Gemini key or Bedrock IAM role, and set CORS origin.
6. Configure DNS and HTTPS. Recommended: Certbot with Nginx; document optional Caddy alternative and avoid running two competing TLS terminators.
7. Build/start Compose, wait for health checks, verify HTTPS/CSP/API headers, and create the first administrator with:

   ```bash
   docker compose -f deploy/aws/docker-compose.aws.yml exec api \
     python -m cloudforge.cli.admin create-admin --username <admin-name>
   ```

8. Verify onboarding, SSE reconnect/polling, chat provider badge, PR PAT non-persistence, artifact provenance, Gate AÃ¢â‚¬â€œC labels, simulation chart, Admin RBAC, backups, logs, and restart behavior.
9. Include rollback/update steps, encrypted DB/artifact backups, secret rotation, and troubleshooting without exposing secret values.

## 8. Design and React craft

- Apply `design-taste-frontend` to the product category: software/developer-tool dashboard, with the real CloudForge UI as the heroÃ¢â‚¬â€not a generic landing-page template. Use one coherent app shell, strong hierarchy, useful empty states, and no decorative visuals that compete with operational data.
- Apply `emil-design-eng` and `review-animations`: motion must have a reason, remain interruptible, respect reduced motion, and stay short. Animate `transform`/`opacity` only; no motion on keyboard-triggered or high-frequency data updates.
- Apply `fix-layout-shift`: reserve chart/table/skeleton dimensions; self-host fonts; test first render, late data, errors, dialogs, and responsive navigation under slow loading at 390px and 1440px.
- Apply `break-ui`: dev-only fixture switch for realistic worst cases (100-character project names, long repository paths, 4,000-character messages, zero/one/many rows, missing calibration values, long provider replies). Do not ship the switch or fixtures into production.
- Apply `vercel-react-best-practices`: parallelize independent page bootstrap requests, deduplicate with TanStack Query, lazy-load heavy chart views, avoid barrel imports and request waterfalls, memoize only expensive derived chart data.
- Recharts/tooltips and dialogs must work with keyboard, screen readers, 200% zoom, narrow widths, dark/high-contrast themes where supported, and reduced motion.
- Do not commit `.taste-skill/`, skill assets, generated screenshots, or local review output.

## 9. CI and verification

Add a dedicated required `frontend-build` job:

1. Checkout; setup Node 22.
2. `npm ci --prefix frontend`.
3. `npm run typecheck --prefix frontend`.
4. `npm test --prefix frontend -- --run`.
5. `npm run build --prefix frontend`.
6. Assert output contains no secret assignments, no inline script blocks, and only local asset references; validate built CSP-compatible smoke page.
7. Run `npm audit --omit=dev --audit-level=high` or document any accepted advisory before merge.

Retain required backend jobs:

```text
ruff check src tests
python -m pytest -m unit -q
python -m pytest -m "integration and not docker and not k3d and not node and not package" -q
python -m pytest -m unit -q --cov=cloudforge --cov-report=term-missing --cov-fail-under=75
python scripts/wheel_smoke.py
uv lock --check
pip-audit against frozen uv export
bandit -r src -lll -q
python scripts/secret_scan.py
```

### Frontend Vitest coverage

- Auth: registration/login/logout/session refresh, role visibility, expired/invalid session.
- CSRF: credentials included, CSRF header present for mutations, omitted for safe methods.
- UX Guide: context contract, suggested prompts, safe deep links, provider badge, keyboard behavior.
- Compatibility banner and monorepo backend picker.
- Artifact Studio: API validation badges, provenance, download/copy, PAT transient-only behavior.
- Evidence: explicit `calibrated_simulation` / `simulated_samples`; no live badge on simulation.
- Charts: stable container dimensions, empty/loading/error states, table equivalence.
- CSP/security: no `dangerouslySetInnerHTML`, no inline scripts, no external CDN assets, no secrets in `VITE_*`.
- Stress fixture: worst-case labels/messages and empty/one/many data states, accessible at a development-only route/query.

## 10. Execution order and deliverables

1. **API contract audit:** document current versus desired OpenAPI shapes and add tests for the UI contracts before component work.
2. **Project and run data:** built-in onboarding, structured route/calibration summaries, stage event persistence and reconnectable SSE.
3. **Evidence and artifacts:** official evidence summary, NetworkPolicy generator/validation semantics, compiler metadata/provenance contract.
4. **Frontend foundation:** `frontend/`, package lock, CSP-safe Vite build, router, typed API client, auth/session/CSRF.
5. **Five views:** Projects/Wizard, Route Intelligence, Artifact Studio, Autoscaling/Evidence, Admin.
6. **CloudForge Guide:** floating accessible drawer, context contract, validated deep links and provider state.
7. **AWS wiring and guide:** static frontend Dockerfile, Compose/Nginx integration, `DOCKER_GID`, AWS Console deployment document.
8. **CI/test/security pass:** frontend-build job, Vitest, production CSP smoke, Python gates, wheel, dependency/security scanners.
9. Present UI screenshots, contracts, test results and diff; stop for review before any further integration action.

## 11. Acceptance criteria

- [ ] `frontend/` builds as static assets; production runs no Node server; Nginx is the only public service.
- [ ] No secrets in any `VITE_*`, frontend storage, browser logs, or API responses; PAT is transient-only.
- [ ] Auth flows use cookie credentials, refresh rotation, and CSRF double-submit correctly.
- [ ] Five views use existing API contracts or documented additions; Admin UI role check is only a convenience and server RBAC remains authoritative.
- [ ] Wizard supports GitHub and built-in FastAPI/Express onboarding, monorepo selection, unsupported compatibility notices, and real stage progress.
- [ ] Route/calibration view shows units, hashes, Gate A fallback honestly, and structured route data.
- [ ] Artifact Studio shows true validator states, provenance, and no fabricated NetworkPolicy.
- [ ] Evidence explorer preserves Gate A/B/C meanings and per-run `execution_mode` / `metric_source`.
- [ ] Chat response contract includes `reply`, `suggested_prompts`, `deep_links`, `provider`; `ui_context` is validated and owner-checked.
- [ ] Simulation chart uses authenticated `/api/simulations/holt`, has accessible table equivalent, and is tagged calibrated simulation.
- [ ] Strict CSP works with production Vite output without inline scripts/styles or external CDN assets.
- [ ] Responsive/layout-shift, worst-case-data, keyboard, reduced-motion, and 200% zoom checks pass.
- [ ] `frontend-build`, Python unit/integration/coverage/wheel/lock/security jobs pass.
- [ ] AWS guide is reproducible from the AWS Console, with encrypted EBS, SSM, 80/443-only inbound, HTTPS, `0600` `.env`, IAM Bedrock option, and CLI admin bootstrap.

## 12. Approved decisions

1. **Workload `networkpolicy.yaml`:** approved default-deny ingress with declared ingress/egress allowlists; keep it distinct from the sandbox Q-12 policy and require review for external dependencies.
2. **Live SSE transport:** approved authenticated runner callbacks using `X-CloudForge-Runner-Token`, API-only persistence to SQLite, reconnectable SSE, and polling fallback.
3. **Chat context contract:** approved optional `{page, project_id, run_id}`; validate ownership server-side and allowlist same-origin deep links only.
4. **CSP/browser secrets:** enforce `script-src 'self'`, no inline scripts or `dangerouslySetInnerHTML`, self-host fonts/icons, and no secret/PAT in `VITE_*`, `localStorage`, or `sessionStorage`. Verify Recharts output under the production CSP; if SVG tooltip styles require inline styles, scope `style-src` narrowly and verify the built bundle.
5. **Skill directory hygiene:** keep locally installed skills ignored in `.gitignore`, add them to `.dockerignore`, and exclude them from `scripts/secret_scan.py`.

## 13. Current worktree note

Local `main` was current at `0d3ef75` when branch `feat/sprint-10-web-dashboard` was created. A pre-existing uncommitted `.gitignore` change adds local skill-directory ignores; it is preserved and must not be staged as Sprint 10 work.

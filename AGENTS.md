# AGENTS.md

## Current repo state

- CloudForge is an implemented Python 3.11+ platform. Application source lives
  under `src/cloudforge`; `pyproject.toml`, `uv.lock`, the GitHub Actions workflow,
  Ruff configuration, pytest suites, benchmark apps, corpora, and Gate evidence
  are committed.
- Use the commands defined by `pyproject.toml` and CI rather than inventing new
  ones: `ruff check src tests`, `python -m pytest -m unit -q`,
  `python -m pytest -m "integration and not docker and not k3d and not node" -q`,
  `python scripts/wheel_smoke.py`, and `uv lock --check`.
- CloudForge itself has no `package.json`; JavaScript/TypeScript belongs to
  analyzed Express workloads and benchmark applications.

## Current gate status

- **Gate A:** the active attempt `20261204T072257Z-cycle1-7cf2d8c` is a **valid
  statistical FAIL** (`valid=true`, `passed=false`, `status=valid_fail`); Q-13 CPU
  and memory fallback are active.
- **Gate B:** live k3d runtime-loop smoke **PASS**; evidence is under
  `artifacts/gate_b/`.
- **Gate C:** 40-run pilot and 480-run bundle produced in
  `calibrated_simulation` / `simulated_samples` mode; evidence is under
  `artifacts/gate_c/`. This is not a live-cluster 480-run claim.
- **Gate D:** security, manifest, configuration, packaging, and CI hardening
  merged; see `DECISIONS.md` Revision 4.

## Authoritative specification

The primary specification is:

`docs/specifications/CloudForge_Project_Report.docx`

`docs/architecture/DECISIONS.md` **Revision 4** is the current binding decision
record; Revision 2 remains authoritative for `Q-01`–`Q-27` wherever it deliberately
differs from the report. All agents must consult the report, the relevant derived
documents, and the decision record before implementation.

Derived documentation:

- `docs/architecture/SYSTEM_ARCHITECTURE.md`
- `docs/architecture/TECHNICAL_REQUIREMENTS.md`
- `docs/architecture/ALGORITHM_SPECIFICATION.md`
- `docs/architecture/IMPLEMENTATION_ROADMAP.md`
- `docs/architecture/EXPERIMENTAL_METHODOLOGY.md`
- `docs/architecture/DECISIONS.md`
- `docs/architecture/OPEN_QUESTIONS.md`

Never silently deviate from these inputs. `Q-28` and `Q-31` through `Q-38` were
approved in Revision 3, and Revision 4 records the Gate A–D outcomes; no question
in the register remains open.

## Approved stack and 16-week scope

In scope:

- Python 3.11+, FastAPI, Pydantic v2, SQLite, Python `ast`, Tree-sitter,
  scikit-learn, Jinja2, and the Kubernetes Python client.
- Analysis of stateless Python FastAPI/Flask and JS/TS Express web/API tiers.
- Docker BuildKit, Hadolint, Kubeconform, K3s/k3d, Grafana k6, Linux cgroups v2
  (`cpu.stat`, `memory.current`, `memory.peak`), Prometheus, Grafana, and Argo CD.
- Layer 0 validation, Layers 1–4, and the Q-14 Revision 2 evaluation:
  12 configurations (seven arms with Arm B's six sweep points) × 2 apps ×
  4 scenarios × 5 runs. Gate C evidence is calibrated simulation; live k3d Gate B
  verification is separate.

Explicitly out of scope unless the Lead Engineer approves an architectural change:

- ST-GNNs and PyTorch Geometric, full React dashboard polish, eBPF socket tracing.
- Legacy C++/Java monoliths and stateful database consensus replication.
- Automated post-deployment rollback and historical/deep-learned autoscaling.

## Agent-to-subsystem ownership

| Agent | Single-owner scope |
|---|---|
| `cloudforge-orchestrator` | Sprint/task coordination across Layers 0–4, gates, integration verification, and narrowly named governance/configuration/diagnostic artifacts. No application-module ownership. |
| `repository-intelligence` | Stage 1 and Layer 0 AST analysis, route/environment extraction, static scores and priors, normalized SHA-256 route hashes, downstream-call-graph change sets. |
| `artifact-compiler` | Stage 2 Jinja2 artifacts, hardened Dockerfiles, CI workflows, Kubernetes manifests, Hadolint/Kubeconform, and two-phase PR content. Synthesizes and validates; does not apply. |
| `sandbox-profiler` | Stage 3a and Layer 0 empirical primitives, isolated runner, k6 probing, boot timing, cgroup measurements, raw measurement records, NetworkPolicy specification. |
| `ml-calibration` | Stage 3b residual-ridge calibration, capacities, resource values, and sole production of `Sprint1GateResult`. Does not re-measure or emit fallback priors. |
| `autoscaling` | Stage 4a/4b per-framework telemetry, admission control, Holt forecasting, first-binding replicas, and online EWMA. Decides; does not administer the cluster generally. |
| `control-plane-engineer` | FastAPI orchestration, Pydantic v2 contracts, SQLite state, GitHub App integration, AST-diff job orchestration, PR workflow. |
| `kubernetes-observability` | K3s/k3d and node profiles, Argo CD, guarded local-cluster enforcement, NetworkPolicy application, Prometheus/Grafana, runtime and cgroup telemetry evidence. |
| `research-validation` | Separate 20-route corpus, frozen gate-input manifest and protocol, benchmark apps/harness/scenarios, 480-run evidence bundle, statistics and reporting without a competing gate verdict. |
| `github-manager` | Issues, branch assignment, commit/PR records, repository hygiene, and approved integration. No source edits or subagents. |
| `cloudforge-guardian` | Independent read-only scope, architecture, permission, ownership, security, and approval audits at four checkpoints. |
| `code-reviewer` | Independent read-only correctness, security, architecture, regression, and test-coverage review. |
| `code-explainer` | Independent read-only line-by-line explanation and report/decision traceability. |

Delegation is centralized through `cloudforge-orchestrator`. The orchestrator may
invoke all 12 CloudForge specialists plus `explore`; it never delegates to
`general`, `build`, or `plan`. Implementation specialists do not spawn subagents.

## Autonomous Execution & Escalation Protocol

### Default: autonomous execution within role and approved task

Agents execute routine work without asking for permission on each command:

- Edit owned code, tests, scripts, infrastructure, benchmark, template, and
  ordinary configuration files through the `edit` tool.
- Run scoped formatters, linters, type checkers, tests, Hadolint, Kubeconform,
  approved locked-toolchain restoration, and reviewed local benchmark commands.
- Use only the guarded execution path for Docker/K3s/kubectl/k6/network operations
  that the agent's role explicitly permits. Raw context-free mutation is not a
  routine command.
- Inspect owned local workload logs and metrics; run non-destructive local Git
  status/diff/log/show/blame/add/commit/branch/switch/fetch/stash operations on
  the assigned CloudForge feature branch.
- Diagnose and retry transient test, dependency, build, lint, port, and YAML
  failures independently, without changing the approved design or weakening a
  control to obtain a pass.

This autonomy never expands an agent's role. Read-only agents inspect and report
only. No agent may execute an external or untrusted repository on the host;
untrusted code stays inside the approved Q-12/Q-34 sandbox.

### Stop and ask the Lead Engineer only for these triggers

1. **Architectural or specification change:** system architecture, mathematical
   equations or parameters, API/schema contracts, core stack, ownership/interface
   contracts, or 16-week scope boundaries.
2. **Major course-changing roadblock:** a new gate failure requiring fallback
   activation beyond the recorded Gate A fallback; unavailable cgroups v2/runtime,
   credentials, hardware, or environment preventing the approved evaluation; or a
   mutually exclusive design choice unresolved by `DECISIONS.md`.
3. **Governance/meta-configuration modification:** `docs/specifications/**`,
   `docs/architecture/**`, `docs/agent-reviews/**`, or `AGENTS.md`.
4. **External or integration action:** push, PR/issue/repository mutation, merge,
   rebase, cherry-pick, revert, branch-protection/settings changes, workflow
   dispatch, or any non-read-only `gh api` operation.
5. **Hard security or irreversible safety boundary:** secrets, untrusted-code
   containment, destructive working-tree/history operations, cluster/namespace
   deletion, or other irreversible actions. Force-push, credential disclosure,
   secret shell access, and destructive OS/root commands are hard denied.

For an escalation, present: **(a)** exact blocker or proposed change, **(b)**
evidence/error output without secret values, **(c)** impact on the project course,
and **(d)** 2–3 concrete options with a recommendation.

Routine autonomy does not remove plan approval, independent code review,
line-by-line explanation, human code approval, or integration approval.

## Permission and safety model

- Normal workspace reads and `.env.example` are allowed; secret `.env` reads ask.
  Secret `.env`, `.env.*`, and `.envrc` edits are denied at any directory depth;
  `.env.example` is the explicit edit exception.
- `docs/specifications/**`, `docs/architecture/**`, `docs/agent-reviews/**`,
  and `AGENTS.md` are governance-gated. Agent-specific routine allows must be
  followed by these asks and the complete deny floor.
- Out-of-workspace filesystem access, `webfetch`, and `websearch` are not
  autonomous for CloudForge roles and are denied for read-only roles. They are
  never a channel for moving workspace content, Git history, or logs off the machine.
- Arbitrary interpreter one-liners, general shell file writers, unscoped wildcard
  readers, and unbounded file deletion/moves are not autonomous. Test and
  toolchain allows are exact reviewed-workspace forms, never external paths or
  remote requirement files. Scoped readers require canonical workspace paths
  without wildcards, multi-path expansion, providers, links, junctions, or `..`
  escape.
- `.git/config` reads are `ask`; `.git/**` edits are denied so hooks and Git
  configuration cannot be modified through a side channel. `.gitignore` edits
  are `ask`. Blanket staging (`git add .`, `-A`, `--all`, `-u`, `-- .`, `./`,
  `:/`, `..`) and `git commit -a`/`-n` forms are also `ask`.
- Guarded cluster/Docker/k6 execution must fail closed on unknown context,
  server, user, CA, certificate identity, unsafe overrides, remote manifests,
  and unsupported endpoint or manifest shapes. Every `kubectl` command uses a
  sanitized kubeconfig snapshot; Docker uses a clean local `config.json`
  (`%USERPROFILE%\.docker-cloudforge`), the default context, and an approved
  local daemon endpoint.
- Kubernetes Secret inspection is `ask` in every casing, flag order, and comma
  list. Raw `docker inspect` is `ask` because it exposes `Config.Env`. Container
  logs and Deployment scaling require an owned `cloudforge-` workload name and
  the same locality checks as other diagnostics.
- All GitHub mutations are `ask`, including push, PR create/edit/merge/comment/
  review, issue mutations, repository/settings changes, workflow dispatch, and
  arbitrary `gh api`. `gh auth token` is denied.
- Force-push, `.env` shell references, PowerShell secret providers, and destructive
  OS/root commands are denied. Protected integration and destructive working-tree
  operations are `ask`.
- Stage explicit approved paths in a dirty worktree; never use blanket staging to
  capture excluded files. Never overwrite uncommitted work.

## Environment notes

The desktop is Windows/PowerShell. Use PowerShell-safe commands and
`.venv\Scripts\...` paths. Ubuntu WSL2 with validated cgroups v2 is the mandatory
profiling environment (Q-25). Shell examples should be cross-platform where
possible.

## Governance records

- `docs/agent-reviews/AGENT_OWNERSHIP_AND_INTERFACES.md` — ownership and contracts.
- `docs/agent-reviews/AGENT_AUTONOMY_ALIGNMENT.md` — historical autonomy alignment audit.
- `docs/agent-reviews/AGENT_READINESS_AUDIT_2.md` — historical readiness record;
  it is not rewritten by the autonomy overhaul and is not silently superseded.

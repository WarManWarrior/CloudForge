# CloudForge — Agent Ownership and Interface Contracts

**Status:** Updated for issue #1 under the Lead Engineer's approved constrained-
autonomy plan. Final configuration approval remains subject to the new autonomy
alignment audit and the mandatory post-implementation checkpoints.
**Applies to:** `AGENTS.md`, `.opencode/agents/*`, `.opencode/opencode.json`,
`scripts/autonomy_guard.py`, `.opencode/autonomy_policy.json`, and permission
diagnostics.
**Authority:** `docs/specifications/CloudForge_Project_Report.docx` plus
`docs/architecture/DECISIONS.md` Revision 2. Those inputs override this contract.
Q-28 and Q-31 through Q-38 remain open.

---

## 1. Ownership rule

Every artifact, module, dataset, and external side effect has exactly one owning
agent. Consumers may read an artifact but must report defects rather than patch
it. No agent self-assigns scope.

The orchestrator owns the delivery process and has a **narrow artifact exception**
for `AGENTS.md`, agent definitions, `.opencode` policy, ownership/review documents,
`scripts/autonomy_guard.py`, `.opencode/autonomy_policy.json`, their security tests,
and permission diagnostics. It owns no application module. `github-manager` owns
issue/branch/PR records and integration; Guardian remains independent.

---

## 2. Ownership map

| # | Responsibility | Owner | Explicitly not owned by |
|---|---|---|---|
| 1 | Route/environment extraction, AST normalization/hashing, static scores and priors, downstream change sets, AST fixtures | `repository-intelligence` | `research-validation` (corpus), `ml-calibration` (calibration) |
| 2 | Separate 20-route corpus, frozen gate-input manifest/protocol, benchmark harness/scenarios, run index/results bundle, statistical reporting | `research-validation` | `ml-calibration` (gate computation), `sandbox-profiler` (raw measurements) |
| 3 | Profiling primitives, k6 runner, cgroup collector, boot timer, raw measurement dataset, isolation evidence, NetworkPolicy specification | `sandbox-profiler` | `ml-calibration` (fitting), `kubernetes-observability` (policy application) |
| 4 | Residual-ridge calibration, calibrated weights/capacities/resources, sole `Sprint1GateResult` | `ml-calibration` | `sandbox-profiler` (measuring), `research-validation` (verdict reporting) |
| 5 | Per-framework middleware/schema, admission, Holt/first-binding controller, EWMA | `autoscaling` | `kubernetes-observability` (cluster enforcement), `artifact-compiler` (HPA manifests) |
| 6 | Jinja2 artifacts, Dockerfiles, CI workflows, manifests, Hadolint/Kubeconform, two-phase content | `artifact-compiler` | `kubernetes-observability` (application) |
| 7 | K3s/k3d and node profiles, Argo CD, guarded local-cluster enforcement, NetworkPolicy application, Prometheus/Grafana, runtime/cgroup evidence | `kubernetes-observability` | `autoscaling` (decisions), `artifact-compiler` (authoring) |
| 8 | Control-plane API, SQLite/migrations, webhooks/installation tokens, pipeline jobs, retention purge | `control-plane-engineer` | `github-manager` (repository records), `autoscaling` (scaling) |
| 9 | Issues, branch assignment, commits/PR records, review records, merge gate, branch protection | `github-manager` | `control-plane-engineer` (product PR automation) |
| 10 | Independent code review and sandbox security verification | `code-reviewer` | every implementation agent |
| 11 | Line-by-line explanation before human code approval | `code-explainer` | `code-reviewer` (findings) |
| 12 | Planning, gates, integration verification, and the narrow governance/diagnostic artifact exception | `cloudforge-orchestrator` | all application specialists |
| 13 | Independent planning, pre-implementation, post-implementation, and pre-integration governance audits | `cloudforge-guardian` | every implementation agent and the orchestrator |

Read-only agents (`cloudforge-guardian`, `code-reviewer`, `code-explainer`) own no
implementation artifact and cannot edit, run shell, or spawn subagents.

---

## 3. Interface contracts

### C1 — `repository-intelligence` → `control-plane-engineer`

Route inventory: `route_id`, method, path template, framework, handler reference,
normalized `ast_hash`, environment keys, and feature trace. Unparsable files are
reported individually; the route set is never silently incomplete.

### C2 — `repository-intelligence` → `ml-calibration`

Static scores/priors with CPU-seconds/request and byte-seconds/request units plus
the feature-to-score mapping. `repository-intelligence` alone emits static and
fallback priors. `ml-calibration` validates dimensions and consumes them; it does
not invent or emit priors. Gate fallback uses unit-appropriate uniform priors,
full-route probing, and AST discovery/hashing; AST parse failure instead produces
an explicit incomplete-input error. Arm D remains an experimental ablation.

### C3 — `research-validation` → `sandbox-profiler`

Scenario definition: name, load shape, duration, ramp, route mix, thresholds,
repetition index, and seed. The profiler executes primitives and does not choose
the matrix or thresholds.

### C4 — `sandbox-profiler` → `ml-calibration`

Raw records: run/route IDs, repetition, seed, timestamps, `usage_usec`,
`nr_throttled`, `nr_periods`, 1-second `memory.current`, per-run `memory.peak`,
latency percentiles, and `Delta t_boot`. Values pass through unmodified.

### C5 — `ml-calibration` → `artifact-compiler`

Calibrated weights, `C_max,cpu`, `C_max,mem`, `M_idle`, `M_peak`, CPU requests,
memory requests, and memory limits. The compiler performs documented template
substitution only and does not recompute the model.

### C6 — `artifact-compiler` → `kubernetes-observability`

Validated manifests with the correct HPA ownership (Q-22). The cluster agent
applies them without editing them to obtain a pass.

### C7 — `autoscaling` → `kubernetes-observability`

Desired replicas, admission configuration, and controller metrics. Return applied
state, 429 rejections, pod events, and readiness timings. Autoscaling does not
perform general cluster administration.

### C8 — `control-plane-engineer` ↔ `github-manager`

Product-side target-repository commits/PR updates follow Q-01 and never merge,
approve, or dismiss reviews. Project-side issues, branch assignment, PR records,
and integration belong to `github-manager`. Baseline/calibrated phase identifiers
must reconcile on both sides.

### C9 — `kubernetes-observability` → `research-validation`

Runtime evidence: cluster/node identity, PodCreated/PodReady timestamps, replica
convergence, readiness, NetworkPolicy drops, and cgroup telemetry. Evidence is
observational; missing evidence is never synthesized.

### C10 — `sandbox-profiler` → `code-reviewer`

Isolation package: namespace/NetworkPolicy configuration, metadata/IPv6 drop
results, quotas, credential-exposure checks, and escape-attempt results. The
reviewer verifies independently; the author does not certify its own control.

### C11 — `cloudforge-orchestrator` → `cloudforge-guardian`

Review request containing task, sprint, owner, issue, branch, scope, planned or
changed files, tests, review findings, and explanation evidence. Guardian returns
PASS/FAIL/BLOCKED with per-check evidence. FAIL or BLOCKED stops the work and
escalates to the Lead Engineer. A PASS is not human approval.

### C12 — Sandbox network isolation

`sandbox-profiler` specifies deny-all egress and pass criteria;
`kubernetes-observability` applies it and verifies CNI enforcement;
`code-reviewer` independently verifies isolation. No agent authors and certifies
the same control. A missing drop, bypass, or unverifiable claim halts profiling.

### C13 — Sprint 1 gate evidence

- `research-validation` supplies the frozen 20-route corpus/gate-input manifest
  and pre-registered protocol, including tie handling and significance procedure.
- `repository-intelligence` supplies static CPU scores and static/fallback priors.
- `sandbox-profiler` supplies raw empirical measurements.
- `ml-calibration` alone emits immutable `Sprint1GateResult` containing CPU
  Spearman `rho`, p-value, and pass/fail. Pass requires both `rho >= 0.60` and
  `p < 0.05`; memory correlation is diagnostic only.
- `research-validation` consumes and reports the result without altering it or
  issuing a competing verdict. Missing inputs/procedure produce
  `invalid/inconclusive`, never a fabricated pass. Gate computation does not
  authorize fallback activation or downstream implementation.

---

## 4. Overlap resolutions

| Overlap | Resolution |
|---|---|
| Control plane vs GitHub manager | Product-side PR automation vs project repository records/integration. Neither merges without human authorization. |
| Compiler vs Kubernetes agent | Compiler synthesizes/validates; Kubernetes agent applies/verifies. |
| Sandbox vs ML calibration | Sandbox measures; calibration fits and derives. Raw data is unchanged. |
| Autoscaling vs Kubernetes agent | Autoscaling decides; Kubernetes agent enforces and reports. |
| Repository intelligence vs research validation | Repository computes scores/priors/hashes; research owns corpus and protocol. |
| ML calibration vs research validation | ML alone computes the gate; research reports it without a competing verdict. |
| Research vs compiler/autoscaling | Research defines configurations/scenarios; implementation agents expose knobs without hardcoding results. |
| Sandbox NetworkPolicy | Specifier, applier, and independent verifier are separate agents. |
| Orchestrator vs control plane | Orchestrator is delivery process and limited governance tooling; control plane is product runtime. |
| Reviewer vs explainer | Reviewer finds defects; explainer teaches the human. Neither approves. |

---

## 5. Constrained autonomy and approval gates

### Routine autonomy

Within an approved task and assigned feature branch, implementation agents may
autonomously edit owned work through the `edit` tool, run scoped formatters,
linters, type checkers, tests, Hadolint/Kubeconform, restore approved locked
toolchains, inspect owned local logs/metrics, and perform non-destructive local
Git work including add/commit/branch/switch/fetch/non-destructive-stash. Routine
local implementation commits are not integration.

`git diff`, `git log`, `git show`, and `git blame` are allowed for local inspection
under the newer Lead Engineer requirement. Their output can still contain sensitive
material in tool output or transcripts; it must not be copied into reports.

Read-only agents and `plan` remain locked. Built-in `general` and `build` do not
inherit CloudForge shell autonomy; their unmatched shell commands remain `ask`.

### Guarded execution only

Raw context-free Docker/Kubernetes/k3d/k6/network mutation is not autonomous.
Permitted operations use fixed `autonomy_guard.py` capabilities, with no caller-
supplied role. The guard, policy, security-critical tests, and both permission
diagnostics are orchestrator-owned and approval-gated. The guard:

- fails closed on missing/malformed/unsupported policy or arguments;
- validates resolved cluster/server/user/CA/client-certificate identity with
  pinned file hashes, rejects impersonation/plugins/proxies, and uses one
  sanitized immutable kubeconfig snapshot for verification and every later
  kubectl invocation. Docker uses a hash-pinned `config.json` (the file the CLI
  loads), allowlists its keys, must use the default context, and restricts to an
  approved local daemon endpoint;
- rejects environment, context, kubeconfig, server, token, role, and privilege
  overrides;
- requires canonical workspace paths and rejects wildcard/multi-path/provider,
  traversal, symlink, and junction escapes;
- validates manifest API/kind/namespace and rejects Secrets, RBAC, privileged or
  host-access content, remote sources, and unsupported shapes. Every container
  class must use an image under the policy's `image_prefix`, be non-root with
  privilege escalation disabled, token automount disabled, no direct/indirect
  Secret references, parsed CPU/memory/ephemeral-storage requests and memory
  limits within protected bounds, requests not above limits, no CPU limits, and
  bounded replicas. Node pinning, priority classes, tolerations, DNS overrides,
  and sysctls are rejected. Volumes are limited to size-bounded `emptyDir`
  and named PVCs; hostPath, CSI/Flex/NFS, Secret, projected, ConfigMap, and
  image-pull-secret volumes are rejected. PVCs require an explicit approved
  storage class, ReadWriteOnce/Filesystem, a bounded storage request, and no
  pre-bound volume, data source, or selector. Autonomous ConfigMaps must be
  empty. HPA, Service, and deny-all-egress NetworkPolicy shapes are checked
  separately, and the sandbox policy must select all pods. Container logs and
  Deployment scaling require an owned `cloudforge-` workload name;
- requires reviewed/hash-pinned k6 scripts and approved loopback endpoints;
  the guard hashes, validates, and executes one immutable script snapshot, and
  rejects imports, re-exports, and data loading unless separately reviewed. Runs
  pass `--no-usage-report`. Child processes receive a minimal scrubbed
  environment. Curl disables `.curlrc` and proxy behavior. Validation and apply
  use the same immutable manifest byte snapshot;
- preserves compiler/profiler/controller/cluster ownership boundaries.

The guard is not an untrusted-repository sandbox, does not resolve Q-34, and does
not authorize execution merely because a permission rule allows its invocation.

### Approval gates retained

- Governance edits: `docs/specifications/**`, `docs/architecture/**`,
  `docs/agent-reviews/**`, `.opencode/**`, `AGENTS.md`, the guard/policy, and their
  security-critical tests require approval.
- All GitHub mutations require approval: push, PR create/edit/merge/comment/
  review, issue mutations, repository/settings/branch protection, workflow
  dispatch, and non-read-only `gh api`. AI review is not human approval.
- Merge/rebase/cherry-pick/revert, reset/clean, destructive checkout/restore,
  stash pop/apply/drop/clear, branch `-D`, namespace/cluster deletion, Docker
  prune/removal, and other destructive or integration actions require approval.
- Kubernetes Secret inspection is `ask` in every casing, flag order, and comma
  list. Raw `docker inspect` is `ask` because it exposes `Config.Env`.
  `git remote -v` and credential-bearing URL configuration are `ask`.
- Secret `.env` shell references, PowerShell secret providers, force-push,
  `gh auth token`, forced `git add`, and destructive OS/root commands are `deny`.
  The `.env` blanket deny is re-asserted after every role-specific rule set.
- Secret `.env`, `.env.*`, and `.envrc` edits are denied; `.env.example` is the
  explicit edit exception. Normal workspace reads are allowed, secret reads ask.
- Arbitrary interpreter one-liners, general shell file writers, unscoped wildcard
  readers, and unbounded file operations are not routine allows. Governance
  changes cannot be made through a shell side channel.
- Stage explicit approved paths in a dirty worktree and never overwrite
  uncommitted work. Parse `opencode.json` before trusting debug output; malformed
  JSON previously degraded to permissive behavior.

### Guardian and human process

Planning review → human plan approval → issue → branch → pre-implementation check
→ implementation/testing → independent code review → post-implementation check →
line-by-line explanation → pre-integration check → human code review/approval →
integration/verification. Routine local autonomy never removes these gates.

---

## 6. Escalation

Escalate only for architectural/specification/ownership/interface changes, major
course-changing roadblocks, governance changes, external/integration actions, or
hard security/destructive boundaries. Sprint 1 gate failure, missing cgroups/
runtime/credentials/hardware, an infeasible 480-run environment, and unresolved
Q-28/Q-31–Q-38 design choices are major roadblocks.

Present exact blocker, sanitized evidence, project impact, and 2–3 options with a
recommendation. A failing non-negotiable gate is never worked around.

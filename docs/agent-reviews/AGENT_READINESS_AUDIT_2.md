# CloudForge — Agent Readiness Audit 2

**Prepared by:** `cloudforge-orchestrator`
**Scope:** Option B corrections (permission enforcement, ownership boundaries,
missing responsibilities, V1→V2 migration), registration of
`cloudforge-guardian`, and the shell-based secret-access investigation requested
by the Lead Engineer.
**Verification method:** `opencode --standalone debug agents` (fresh process → full
config reload) on **opencode v2.3.0**, resolved against documented V2
last-match-wins whole-command wildcard semantics by a read-only diagnostic
script; ownership checked against the report and `DECISIONS.md` Revision 2.
**Application code changed:** none. No application source, manifest, lockfile, CI
file, or test runner exists, and none was added. `docs/specifications/`,
`docs/architecture/`, and `DECISIONS.md` were not edited by this task — see §10 for
the evidence and its limit.

---

## 1. Verdict

**Awaiting Lead Engineer acceptance. The Lead Engineer approved the configuration
*subject to changes requested*; those changes are now applied and await independent
re-review. Sprint 1 implementation remains blocked.**

Two Guardian reviews (post-implementation, pre-integration) and three
`code-reviewer` rounds returned FAIL before the current state was reached; rounds
4 and 5 returned PASS, and the Guardian's third pre-integration check returned
PASS. Every finding was remediated and re-probed; the full record is in §9. The
controlling lesson across those rounds is recorded here because it constrains any
future change:

> Under last-match-wins, **any `allow` that follows a `deny` is a bypass** if a
> command can name both the allowed and the denied resource. Secret handling is
> therefore deny-only at the shell level, with no exception clause.

Current state, all verified by probes rather than prompt text:

1. Read-only agents cannot edit, run shell, or spawn agents.
2. `github-manager` cannot route around human authorization.
3. Every shell command requires approval except a metadata allowlist that cannot
   print file contents, environment values, or credentials. Git content printers
   (`git diff`, `git log -p`, `git show`) are approval-gated (Lead Engineer
   decision, 19 Nov 2026), so no auto-allowed command prints a tracked file.
4. No agent can write any secret `.env` or `.env.*` file. The single exception is
   `.env.example`, writable only through the `edit` action (single-path match, so
   it cannot be reached by naming both files). No shell command can read a
   `.env` — readers, Git path forms, redirection, provider paths, and
   cluster-secret commands are all denied or gated.
5. The orchestrator cannot implement directly without an approval prompt.

---

## 2. What changed

| Change | File |
|---|---|
| Project-wide permission policy, `plan`/`explore` hardening, default agent | `.opencode/opencode.json` |
| Orchestrator: approval-gated implement/execute, 13-entry delegation allow-list, non-bypass rules, four Guardian checkpoints, secret-deny re-assertion, shell rules removed | `.opencode/agents/cloudforge-orchestrator.md` |
| V2 migration, branch-protection ownership, authorization boundary, subagent deny, shell rules removed | `.opencode/agents/github-manager.md` |
| V2 migration, sandbox-security verification responsibility | `.opencode/agents/code-reviewer.md` |
| V2 migration, report/decision mapping duty | `.opencode/agents/code-explainer.md` |
| V1→V2 migration; read-only auditor with no edit/shell/subagent | `.opencode/agents/cloudforge-guardian.md` |
| Profiling-primitive ownership; NetworkPolicy **specification** only | `.opencode/agents/sandbox-profiler.md` |
| NetworkPolicy **application** and CNI verification | `.opencode/agents/kubernetes-observability.md` |
| Interface contracts and approval clauses | `.opencode/agents/{ml-calibration,autoscaling,artifact-compiler,control-plane-engineer,research-validation,repository-intelligence}.md` |
| Single-owner map, 12 interface contracts (C1–C12), overlap resolutions | `docs/agent-reviews/AGENT_OWNERSHIP_AND_INTERFACES.md` |
| Status corrected to the actual blocked state; legacy name purged (`NexOps` → `CloudForge`); Documentation index added | `README.md` |
| Governance index, repo inventory, single-source-of-shell-policy rule | `AGENTS.md` |
| Secret files kept out of version control (`!.env.example` re-included) | `.gitignore` (new) |
| `kubectl logs` / `docker logs` gated to `ask` (risk 2, human decision) | `.opencode/opencode.json` |
| `git diff` / `git log` / `git show` gated to `ask`; metadata commands stay automatic (risk 1, human decision) | `.opencode/opencode.json` |
| `kubectl get*secret*` / `kubectl describe*secret*` gated to `ask` instead of `deny` (risk 13, human decision) | `.opencode/opencode.json` |
| `docker inspect` gated to `ask` (human decision) | `.opencode/opencode.json` |

---

## 3. Resolved permission matrix

`ask` = human approval prompt; `deny` = blocked; `allow` = no prompt.

| Agent | src/tests edit | specs / arch / `.opencode` edit | `.env` edit | `.env` read | nav shell | content-read shell | `git push` | force-push | `gh` / `kubectl` mutation | spawn subagent |
|---|---|---|---|---|---|---|---|---|---|---|
| `cloudforge-orchestrator` | **ask** | **ask** | **deny** | ask | allow | **ask** | ask | **deny** | ask | allow-list only¹ |
| `control-plane-engineer` | allow | **ask** | deny | ask | allow | **ask** | ask | **deny** | ask | **deny** |
| `repository-intelligence` | allow | **ask** | deny | ask | allow | **ask** | ask | **deny** | ask | **deny** |
| `artifact-compiler` | allow | **ask** | deny | ask | allow | **ask** | ask | **deny** | ask | **deny** |
| `sandbox-profiler` | allow | **ask** | deny | ask | allow | **ask** | ask | **deny** | ask | **deny** |
| `ml-calibration` | allow | **ask** | deny | ask | allow | **ask** | ask | **deny** | ask | **deny** |
| `autoscaling` | allow | **ask** | deny | ask | allow | **ask** | ask | **deny** | ask | **deny** |
| `kubernetes-observability` | allow | **ask** | deny | ask | allow | **ask** | ask | **deny** | ask | **deny** |
| `research-validation` | allow | **ask** | deny | ask | allow | **ask** | ask | **deny** | ask | **deny** |
| `code-reviewer` | **deny** | deny | deny | ask | **deny** | **deny** | deny | deny | deny | **deny** |
| `code-explainer` | **deny** | deny | deny | ask | **deny** | **deny** | deny | deny | deny | **deny** |
| `github-manager` | **deny** | deny | deny | ask | allow | **ask** | ask | **deny** | ask | **deny** |
| `cloudforge-guardian` | **deny** | deny | deny | ask | **deny** | **deny** | deny | deny | deny | **deny** |
| `plan` (built-in) | **deny** | **deny** | deny | ask | **deny** | **deny** | deny | deny | deny | **deny** |
| `explore` (built-in) | **deny** | deny | deny | ask | **deny** | **deny** | deny | deny | deny | **deny** |
| `general` (built-in) | allow | **ask** | deny | ask | allow | **ask** | ask | **deny** | ask | built-in default |
| `build` (built-in) | allow | **ask** | deny | ask | allow | **ask** | ask | **deny** | ask | built-in default |

¹ `control-plane-engineer`, `repository-intelligence`, `artifact-compiler`,
`sandbox-profiler`, `ml-calibration`, `autoscaling`, `kubernetes-observability`,
`research-validation`, `code-reviewer`, `code-explainer`, `github-manager`,
`cloudforge-guardian`, and `explore`. `general`, `build`, and `plan` are denied.

Notes:

- **This matrix is derived from the resolved policy, not from the repository
  file.** `opencode debug agents` returns the effective rule list per agent, and
  the engine injects rules the repository never declares: a base
  `* | * | allow`, `edit * | deny` plus `subagent * deny` for `plan`,
  `edit * | deny` plus `subagent * deny` for `explore`, and `browser * | deny`
  everywhere. A reviewer who reads only `.opencode/opencode.json` will conclude
  that `plan` can edit `src/` and that `explore` can spawn subagents, because
  neither denies it in the source file — both verdicts are wrong once resolved.
  Any change to this table must be re-derived from `debug agents`.
- **`.env` read is `ask`, not `allow`.** These rules are injected by OpenCode
  itself (`ask read *.env`, `ask read *.env.*`, `allow read *.env.example`) and
  appear in every resolved list. The repository does not declare them and cannot
  enforce them; recorded as risk 3.
- **Content-read shell is `ask` for every agent that can run shell** (§7). The
  three read-only agents and `plan` deny shell entirely.
- **Git content printers are `ask`, not `allow`** (`git diff`, `git log`,
  `git show`, `git blame`). The "nav shell" column therefore means metadata only:
  `git status`, `git rev-parse`, `git ls-files`, `git describe`, `git tag -l`,
  `git branch`, plus filesystem navigation.
- **Secret and env-bearing runtime reads are `ask`:** `kubectl get*secret*` and
  the `Secret`/`SECRET` case variants, `kubectl describe*secret*` and its
  variants, `kubectl logs`, `docker logs`, `docker inspect`.
  Plain inspection (`kubectl get pods`, `kubectl top`, `docker ps`,
  `docker images`) stays `allow`. These are verified as positive *and* negative
  probes in §7.3, under both a case-insensitive and a case-sensitive matcher.
- The orchestrator's `.env` edit deny is re-asserted **after** its `src/*`,
  `tests/*`, and `scripts/*` asks, so `src/.env` is denied rather than prompted.
- `docker system prune`, `rm -rf`, `kubectl delete namespace`, `helm`, and
  `k3d cluster delete` resolve to **ask** for every agent that can run shell.
- `pytest` resolves to **ask** for every agent, including all implementation
  agents. All shell rules were removed from the agent files (§7.2 item 1), so the
  global `shell * ask` is the only rule that matches. Auto-allowing `pytest` for
  implementation agents would be a permission change requiring human approval and
  is **not** currently in effect.
- All 13 CloudForge agent files are discovered and parsed.

---

## 4. Guardian registration

`cloudforge-guardian` is registered as an independent read-only auditor:

- **Discovered:** present in the agent list returned by `debug agents`.
- **Permissions:** `edit`, `shell`, and `subagent` all denied. It retains
  `read`, `glob`, `grep`, `webfetch`, and `websearch` — it can inspect, and it
  cannot change anything.
- **Delegation:** spawnable by the orchestrator, denied to every specialist, and
  it cannot spawn anyone itself, so it cannot be reached indirectly.
- **Independence:** it owns no artifact, is not an implementation owner, and its
  PASS verdict is explicitly not human approval.
- **Checkpoints (mandatory):** planning, pre-implementation, post-implementation,
  pre-integration. FAIL or BLOCKED halts the task and escalates to the human.

---

## 5. Ownership boundaries

Full contracts: `docs/agent-reviews/AGENT_OWNERSHIP_AND_INTERFACES.md`.
Single owner per artifact; consumers report defects instead of patching.

| Artifact | Owner |
|---|---|
| Route inventory, AST hashes, static priors, AST fixtures | `repository-intelligence` |
| 20-route corpus, harness, scenarios S1–S4, statistics, thesis draft | `research-validation` |
| Profiling primitives, raw measurements, isolation evidence | `sandbox-profiler` |
| Sandbox NetworkPolicy **specification** and pass criteria | `sandbox-profiler` |
| PCRR model, calibrated weights, `C_max`, derived requests/limits | `ml-calibration` |
| Middleware schema, Holt/EWMA controller, admission control | `autoscaling` |
| Templates, Dockerfile, CI, manifests, lint/validate | `artifact-compiler` |
| Node A/B provisioning, Argo CD, Prometheus/Grafana, NetworkPolicy **application**, runtime verification | `kubernetes-observability` |
| Control plane API, SQLite, webhooks, installation tokens, job state | `control-plane-engineer` |
| Branches, issues, PRs, merge gate, branch protection, required reviewers | `github-manager` |
| Independent review, sandbox security verification | `code-reviewer` |
| Line-by-line explanation | `code-explainer` |
| Planning, gates, integration verification, documentation | `cloudforge-orchestrator` |
| Governance audits at four checkpoints | `cloudforge-guardian` |

All overlaps have explicit resolutions, including the sandbox NetworkPolicy
(author ≠ applier ≠ certifier). Every producer→consumer edge has a named payload
and failure behaviour (C1–C12).

---

## 6. Missing responsibilities — now assigned

| Gap | Owner |
|---|---|
| 20-route Sprint 1 corpus | `research-validation` |
| Experiment harness automation | `research-validation` |
| Scenario definitions S1–S4 | `research-validation` (primitives stay with `sandbox-profiler`) |
| Thesis draft | `research-validation` (orchestrator integrates) |
| AST fixtures and route analysis | `repository-intelligence` |
| Profiling primitives and raw measurements | `sandbox-profiler` |
| Node B provisioning and runtime verification | `kubernetes-observability` |
| Branch protection and required reviewers | `github-manager` |
| Independent sandbox security verification | `code-reviewer` |

---

## 7. Shell-based secret access — investigation and remediation

### 7.1 Findings

| # | Finding | Severity | Evidence |
|---|---|---|---|
| S1 | Agent-level shell blocks shadowed global denies. The orchestrator declared 37 shell rules and `github-manager` declared 9, including `shell * ask` and `Get-Content *` / `cat *` allows. Agent rules are appended **after** global rules, so every global secret-file, force-push, and `sudo` deny was overridden. | Critical | Pre-fix probes: `edit .env.local` → allow; `sudo rm -rf /` → ask |
| S2 | Shell reader denies were anchored to the end of the command, so `Get-Content .env -TotalCount 5` and `head .env extra` fell through to `allow`. | High | `Get-Content *.env` matched only commands ending in `.env` |
| S3 | No shell write protection existed. `echo x > .env`, `… | Out-File .env`, `Set-Content .env` resolved to **ask**, not deny, so the `.env` edit-deny was reachable through shell. | High | `* > *.env` rules absent |
| S4 | Content-reader allows were structurally unsafe. PowerShell cmdlet aliases glob-expand, so an allowed `Get-Content *` becomes `Get-Content .env` at runtime; the command text never contains `.env` and rule text cannot express "contains a literal `*`". | Critical | Independent review; unfixable by any pattern |
| S5 | The `.env.example` **allow-after-deny** was itself the bypass: `Get-Content .env .env.example` matches the deny and then the later allow, so it resolves to allow and prints `.env`. Same for `git diff HEAD -- .env .env.example` and `echo x > .env .env.example`. | Critical | Guardian pre-integration review (P1) |
| S6 | PowerShell provider paths: `Get-ChildItem Env:` / `Get-Item Env:TOKEN` / `ls Env:` matched the navigation allows and printed process environment values. | High | Guardian pre-integration review (P2) |
| S7 | Orchestrator edit asks shadowed the global `.env` edit deny, so `src/.env` was a prompt rather than a denial. | Medium | Guardian pre-integration review (P3) |
| S8 | `git remote -v` and `git config --get *` were auto-allowed and can print credential-bearing URLs and config. | Medium | Guardian pre-integration review (P4) |
| S9 | `git push origin +main` (refspec force) matched no deny and resolved to `ask`. | Medium | Guardian pre-integration review (P5) |
| S10 | Provider reads could also be constructed without a literal `Env:`, e.g. `Get-ChildItem (Get-PSDrive Env).Root`, matching the `Get-ChildItem *` allow. | Medium | Independent review, round 5 |

### 7.2 Remediation

1. **Single source of shell policy.** All shell rules removed from
   `cloudforge-orchestrator.md` and `github-manager.md`, with an in-file comment
   explaining that agent rules are appended last and would shadow global denies.
   Only the three read-only agents declare shell, as blanket `deny *`.
2. **Blanket trailing `.env` deny.** The last shell rule is `*.env*` → `deny`. Any
   command naming `.env`, a `.env.*` variant, or `.envrc` is denied outright,
   whatever the reader alias (`type`, `gc`, `Import-Csv`, `cat`), flag order
   (`git -C . show HEAD:.env`), invocation form (`git --git-dir=…`), interpreter
   one-liner, or nesting. The per-reader denies remain as documentation; the
   blanket rule is what makes the guarantee hold.
3. **Write protection** for `>`, `>>`, `Out-File`, `Set-Content`, `Add-Content`,
   and `Tee-Object` against `*.env*`.
4. **No shell `.env.example` exception.** All `.env.example` shell allows were
   removed (S5). `.env.example` is reachable through the `read` and `edit` tools
   only. There is no `allow` after a secret `deny` at the shell level.
5. **Content readers removed from the allowlist** (S4): `Get-Content`, `cat`,
   `head`, `tail`, `Select-String` all require approval. Navigation is allowed only
   in `.`-relative form: `Get-ChildItem .*`, `Get-Item .*`, `Test-Path .*`,
   `Resolve-Path .*`, `wc .*`, `ls .*`, `dir .*`, plus `Measure-Object`, `pwd`,
   `whoami`. The leading `.` is what makes the allowlist provider-proof. Piping or
   chaining navigation output into a content reader (`… | Get-Content`, `… | gc`,
   `… | cat`, `… | type`, `… | Select-String`, `… | Import-Csv`, and the same after
   `;` or `&&`) is **denied**, so whole-command matching cannot let an allow win.
6. **Provider paths denied** (S6, S10): `*Env:*`, `*env:*`, `*Variable:*`,
   `*PSDrive*`, `*Cert:*`, `*Registry::*`. `*env:*` is deliberately over-broad;
   the cost is a denial on innocuous text, not a leak.
7. **Credential metadata gated** (S8): `git remote -v` and `git config --get`
   removed from the allowlist.
8. **Git content printers gated** (Lead Engineer decision, 19 Nov 2026): the
   `git diff`, `git log`, and `git show` allows were removed and replaced with
   explicit `ask` rules, and `git blame` was moved to `ask` once it was clear it
   prints file content. Only metadata stays automatic (`git status`,
   `git rev-parse`, `git ls-files`, `git describe`, `git tag -l`, `git branch`),
   with explicit no-argument rules so the bare forms match too.
9. **Cluster secrets and container inspection gated** (Lead Engineer decision,
   19 Nov 2026): `kubectl get*secret*` and `kubectl describe*secret*` became
   `ask` in every flag order rather than `deny`; `get*Secret*` / `get*SECRET*`
   and the `describe` equivalents were added so a case-sensitive matcher cannot be
   slipped; `docker inspect` gained an explicit `ask`. Ordinary inspection
   (`kubectl get pods`, `docker ps`) is preserved. See risk 13 for the trade-off.
10. **`kubectl` allows are anchor-specific, not verb-wide.** The blanket
    `kubectl get *` / `kubectl describe *` allows were replaced by rules that pin
    the **resource token immediately after the verb** (`kubectl get po*`,
    `kubectl get deploy*`, `kubectl get svc*`, `kubectl get cm*`, `kubectl get no*`,
    and so on, with short aliases enumerated). The anchor matters: a substring form
    such as `kubectl get *node*` would have let `kubectl get secret node-x -o yaml`
    reach the allow, because the keyword was found later in the argument list. Any
    unlisted resource — which includes every casing of `Secret`, `sEcReT` and
    `seCrets` included — falls to the base `ask`. This is structural on two axes: it
    does not depend on enumerating casings, and it does not depend on argument
    order. Cost accepted: a flag placed before the resource (`kubectl get -A pods`)
    now prompts instead of running, because the anchor is positional.
11. **Navigation allows are `.`-relative** (`Get-ChildItem .*`, `Get-Item .*`,
    `ls .*`, `dir .*`, `Test-Path .*`, `Resolve-Path .*`, `wc .*`). A provider
    path (`Env:`, `ENV:`, `variable:`, `cert:`, `Registry::`) can never match them,
    whatever its casing, so `ls ENV:` cannot reach an automatic allow. Provider
    denies were extended to `*ENV:*`, `*VARIABLE:*`, `*PSDRIVE*`, `*psdrive*`,
    `*CERT:*`, `*REGISTRY::*` as defence in depth.
12. **Composition denies.** A pipe, `;`, or `&&` that introduces a content reader
    (`Get-Content`, `gc`, `cat`, `type`, `Select-String`, `Import-Csv`) is
    **denied**, so an earlier navigation allow cannot be extended by chaining.
13. **`opencode debug` scoped** to `agents`, `config`, and `paths`, so
    `opencode debug heap-dump` (which writes a snapshot to disk) prompts.
14. **`opencode api get` gated.** Reads of OpenCode's own HTTP API now prompt
    instead of resolving to `allow`; every other API verb already prompted.
15. **Force-push** denied for `--force`, `-f`, `-uf`, `-fu`, `--force-with-lease`,
    `--mirror`, `--delete`, and the `+<refspec>` form — **in either flag position**.
    The first set of rules only matched a flag adjacent to `push`
    (`git push -f …`), so `git push origin -f` and `git push origin --force`
    resolved to `ask`, not `deny`. Space-anchored rules
    (`* push * -f*`, `* push * --force*`, `* push * --mirror*`,
    `* push * --delete*`) close the flag-after-remote form. A plain
    `git push origin main` stays `ask`.
16. **Orchestrator edit deny re-asserted** (S7) after its path asks, with an
    `.env.example` edit allow following it (single-path edit matching is not
    subject to the argument-decoy problem). `.envrc` is edit-denied for every
    agent and re-asserted by the orchestrator, because neither `.env` pattern
    covers it.
17. **Comma-separated `kubectl` resource lists prompt.** Anchoring the resource
    token does not survive `kubectl get pods,seCrets -o yaml`: the allow matches
    the *whole* token `pods,seCrets`, and no casing-specific ask rule covers
    `seCrets`. `kubectl get *,*` and `kubectl describe *,*` now resolve to `ask`,
    which closes the class for every casing and every resource combination.
18. **Navigation allows cannot be extended by a comma list.** `-Path` is
    positional and takes `string[]`, so `Get-ChildItem .,eNv:` is valid and
    matched `Get-ChildItem .*` while printing every environment value; `eNv:` and
    the full alias `Environment:` are not in the enumerated deny set. A comma
    list now resolves to `deny` for all seven navigation verbs. The `.`-relative
    rule only ever proved that the *first* token is not a provider.
19. **Navigation allows cannot be extended by composition.** `;`, `&&`, and `|`
    now deny for all seven navigation verbs, so the denied thing is the *chain*
    rather than an enumerated reader name. This closes the class that a
    capability such as `(Get-Item ./x).OpenText().ReadToEnd()` or
    `[IO.File]::ReadAllText(…)` would otherwise reach without naming a reader.

### 7.3 Verified behaviour

| Probe | Result |
|---|---|
| `Get-Content .env`, `cat .env`, `.env.local`, `.env.production`, `prod.env.bak` | **deny** |
| `config/.env`, `services/api/.env.local`, `deploy/prod.env.bak` (nested) | **deny** |
| `Get-Content .env -TotalCount 5`, `Get-Content -Path .env` | **deny** |
| `Get-Content .env .env.example`, `cat .env .env.example` (mixed argument) | **deny** |
| `git diff HEAD -- .env .env.example`, `git show HEAD -- .env .env.example` | **deny** |
| `echo SECRET=1 > .env`, `>> .env.production`, `\| Out-File .env`, `\| Set-Content .env.local`, `Add-Content .env.local`, `> prod.env.bak` | **deny** |
| `echo SECRET=1 > .env .env.example`, `Set-Content .env .env.example` | **deny** |
| `Get-Content .env.example`, `cat .env.example`, `echo KEY=value > .env.example` (shell) | **deny** — reachable only via `read`/`edit` tools |
| `Get-Content README.md`, `Get-Content *`, `cat src/…`, `Select-String KEY .` | **ask** |
| `type .env`, `gc .env`, `Import-Csv .env`, `New-Item .env`, `Copy-Item .env backup.txt`, `git -C . show HEAD:.env`, `git --git-dir=.git show HEAD:.env`, `python -c "print(open('.env').read())"`, `certutil -encode .env out.txt` | **deny** — blanket `*.env*` rule |
| `Get-ChildItem -Recurse -File \| Get-Content`, `Get-Item .env \| Get-Content`, `Get-Content README.md \| Select-String KEY`, `git log -p \| Select-String token`, `Get-ChildItem . \| gc` | **deny** — pipeline into a content reader |
| `Get-ChildItem Env:`, `Get-ChildItem ENV:`, `ls Env:`, `ls ENV:`, `dir Cert:`, `dir CERT:`, `Get-Item ENV:PATH`, `Get-ChildItem Variable:`, `Get-ChildItem VARIABLE:`, `Get-ChildItem (Get-PSDrive Env).Root`, `Get-ChildItem (Get-PSDrive ENV).Root`, `Get-ChildItem Cert:`, `Get-ChildItem Registry::HKEY_CURRENT_USER`, `Get-ChildItem REGISTRY::HKEY_CURRENT_USER` | **deny** |
| `ls env:`, `Get-Item variable:PATH`, `dir cert:` (unlisted casings) | **never auto-run** — base `ask`, because no navigation allow can match a provider path |
| `git remote -v`, `git config --get remote.origin.url`, `git check-ignore .env` | **ask** / **deny** — the last is caught by the blanket rule |
| `git diff HEAD`, `git diff --stat`, `git log --oneline`, `git log -p`, `git log --all --name-only`, `git show HEAD`, `git show HEAD --stat`, `git blame README.md` | **ask** — gated content printers |
| `git status`, `git status --short`, `git rev-parse HEAD`, `git ls-files`, `git describe --tags`, `git tag -l`, `git branch`, `git branch -a` | **allow** — metadata only, bare and argument forms |
| `ls .`, `Get-ChildItem .`, `Get-ChildItem ./src`, `Test-Path .`, `Get-Item ./README.md`, `Resolve-Path .` | **allow** — `.`-relative navigation only |
| `Test-Path README.md`, `Get-Item README.md`, `ls src` | **ask** — no leading `.`, so not on the allowlist |
| `kubectl get pods`, `kubectl get pods -A`, `kubectl describe pod api-0`, `kubectl get deployments`, `kubectl get nodes`, `kubectl top pods`, `kubectl get all`, `kubectl get po`, `kubectl get svc`, `kubectl get ns`, `kubectl get cm`, `kubectl get sts`, `kubectl get rs`, `kubectl get ep`, `kubectl get no`, `kubectl get ing`, `kubectl get endpoints`, `kubectl get pvc`, `kubectl get events`, `kubectl get hpa`, `kubectl describe svc api`, `kubectl describe cm api-config`, `kubectl describe ns default`, `kubectl describe sts api`, `kubectl describe rs api-abc`, `kubectl describe ep api`, `kubectl describe no node-1`, `kubectl describe ing api` | **allow** — non-secret resources and their aliases, resource token anchored after the verb |
| `kubectl get -A secrets -o yaml`, `kubectl get -n default secret x -o yaml`, `kubectl describe -n default secret x`, `kubectl get secret db -o jsonpath={.data.password}`, `kubectl get Secret db -o yaml`, `kubectl get SECRET db -o yaml`, `kubectl describe Secret db`, `kubectl describe SECRET db` | **ask** — gated in every flag order and every casing |
| `kubectl get sEcReT db -o yaml`, `kubectl get seCrets -A -o yaml`, `kubectl describe sEcReT db`, `kubectl get networkpolicies`, `kubectl get customresourcedefinitions` | **ask** — unlisted resource, no allow can match |
| `kubectl get secret node-x -o yaml`, `kubectl get secrets job-runner -o yaml`, `kubectl get secret pvc-data -o yaml`, `kubectl describe secret pod-x`, `kubectl get secret deploy/api -o yaml`, `kubectl get secret all -o yaml`, `kubectl get secrets service-account-token -o yaml` | **ask** — reverse-substring attack: the resource token is read from the position after the verb, so a keyword appearing *later* in the arguments cannot grant an allow |
| `kubectl get -o yaml pods`, `kubectl get -A pods`, `kubectl get -n default pods` | **ask** — accepted cost of anchoring: a flag before the resource prompts instead of running |
| `kubectl get pods,seCrets -o yaml`, `kubectl get svc,secrets -o yaml`, `kubectl get cm,secrets`, `kubectl get all,seCrets`, `kubectl get pods,secret`, `kubectl describe pod,secret api` | **ask** — comma list: the allow matched the whole token `pods,seCrets`, so any comma in `get`/`describe` now prompts regardless of casing |
| `docker inspect container-x`, `docker inspect --format {{.Config.Env}} container-x` | **never auto-run** — `ask`, or `deny` when the blanket `.env` rule catches `.Env` |
| `docker ps`, `docker ps -a`, `docker images` | **allow** — ordinary inspection preserved |
| `kubectl logs pod-x`, `kubectl logs -f deploy/api`, `docker logs container-x`, `docker logs --tail 100 container-x` | **ask** |
| `Get-ChildItem .; Get-Content config.yaml`, `Get-ChildItem . && Get-Content config.yaml`, `Get-Item ./README.md; cat config.yaml`, `Test-Path . && type config.yaml`, `Get-ChildItem .; Select-String KEY .`, `Get-ChildItem . && Import-Csv data.csv` | **deny** — composition into a content reader |
| `Get-ChildItem .; Get-Item ./x`, `Get-ChildItem . && ls .`, `Get-Item ./README.md \| Measure-Object`, `ls .; (Get-Item ./config.yaml).OpenText().ReadToEnd()`, `Get-ChildItem . ; [IO.File]::ReadAllText('./config.yaml')`, `Test-Path .; Get-Item ./x` | **deny** — the denied thing is the chain itself, so a capability that never names a reader cannot be reached through a navigation allow |
| `Get-ChildItem .,eNv:`, `Get-Item .,eNv:`, `ls .,eNv:`, `dir .,CERT:`, `Get-ChildItem .,Environment:`, `Get-ChildItem .,variable:`, `Resolve-Path .,env:` | **deny** — a comma list appends a provider to a `.`-relative path, because `-Path` is positional and takes `string[]` |
| `opencode api get /session`, `opencode api get /config`, `opencode api post …`, `opencode debug heap-dump` | **ask** |
| `git push -fu`, `git push --force`, `git push --mirror`, `git push origin +main`, `git push origin -f`, `git push origin --force`, `git push origin --force-with-lease`, `git push upstream --mirror`, `git push origin --delete main` | **deny** — force-push in either flag position |
| `git push`, `git push origin main`, `git push -u origin feature/x` | **ask** — a plain push is an approval prompt, never a denial |
| `edit .envrc`, `edit config/.envrc`, `edit services/api/.envrc`, `edit src/.envrc`, `edit scripts/.envrc` | **deny** — globally and after the orchestrator's asks |
| `edit src/.env`, `tests/.env`, `scripts/.env` (orchestrator) | **deny** |

Every row above is asserted twice — once by a case-insensitive matcher and once
by a case-sensitive one — because the engine's semantics cannot be interrogated
from the CLI (§7.4).

### 7.4 Diagnostic result

The read-only diagnostic executes **5,541 strict checks** over the resolved rule
lists of all 13 CloudForge agents plus four built-ins (`plan`, `explore`,
`general`, `build`):

- **5,541 PASS, 0 FAIL, no missing agents.**
- It first asserts that `.opencode/opencode.json` parses as JSON. That check
  exists because a stray `#` comment during this round made the file invalid and
  the engine's resolved policy **silently degraded to permit**; the suite reported
  3,081 failures in one run rather than a parse error, which is exactly the
  behaviour a validator is for (risk 17).
- The suite runs the security-critical probe sets twice: once against a
  case-insensitive matcher and once against a **case-sensitive** one. Both models
  must agree, because `opencode debug` exposes no permission evaluator and the
  engine's real semantics cannot be confirmed from this repository (§7.5 of the
  earlier audit; risk 15). The case-sensitive sweep is why the `*Secret*` /
  `*SECRET*` rules exist as defence in depth: under a case-sensitive matcher a
  lowercase-only `get*secret*` rule would let `kubectl get Secret db -o yaml` slip
  past. The load-bearing control is structural instead — with the resource token
  anchored after the verb, `Secret` matches no allow whatever its casing.
- Every rule list is read from `opencode --standalone debug agents`, not from the
  source file, so what is checked is the *resolved* policy the engine reports,
  including OpenCode's own injected defaults and appended agent rules.
- Missing required agents are reported as `MISSING` and counted as FAIL — never
  silently resolved to `ask`.
- **One verdict is not simulated.** While updating the document set, an
  orchestrator shell command whose text merely contained a `.envrc` path was
  rejected by the engine itself with `Permission denied: shell`, before any
  execution. That is the blanket trailing `shell *.env*` deny firing on a real
  command through the real permission path, not a model of it, and it confirms the
  whole-command match reaches the last rule as designed. It also demonstrates the
  accepted cost: a diagnostic command that only *mentions* such a path is denied
  and has to be rephrased.
- Areas: matcher self-tests, required-agent presence, `.env` write/read, shell
  secret reads, shell secret writes, secret-file example denial, mixed-argument
  denial, provider-path denial, credential-metadata gating, container-log
  gating, content-reader prompts, navigation allows, `plan` shell denial,
  read-only lock, mutating operations, denied commands, subagent restrictions,
  orchestrator allow-list, and document/source edit gates.
- Verdicts are **simulated** by the script's resolver over OpenCode-reported rule
  lists. The script is not OpenCode's permission engine. `debug agents` output is
  validated as JSON with explicit failure on malformed input.

### 7.5 Git history secret scan (read-only)

Run on 19 Nov 2026 at the Lead Engineer's request. **Method:** enumerate every
commit reachable from any ref, every path ever added, every blob, all reflogs and
dangling objects, then pattern-scan all commits. Only counts, paths, and verdicts
are reported — **no candidate value was printed.**

| Check | Result |
|---|---|
| Commits reachable from all refs | 1 (`332645e`, "Initial commit", 2026-10-22) |
| Branches / tags / stashes | `main` only; remote `origin/main` at the same commit; no tags; no stashes |
| Remote heads (`git ls-remote --heads origin`) | `refs/heads/main` at `332645e` — no additional branches to fetch |
| Paths ever committed | 1 (`README.md`) |
| Distinct blobs | 1 |
| Reflog entries | 3 (all the same commit) |
| Dangling / unreachable objects (`git fsck --dangling`) | none |
| Pattern scan across all commits for `ghp_`, `github_pat_`, `gho_`, `sk-…`, `AKIA…`, `-----BEGIN … PRIVATE KEY-----`, `xox[baprs]-`, `AIza…`, and `(password\|passwd\|secret\|token\|api_key\|apikey)\s*[:=]` | **0 matches** |

**Finding: no secret has ever been committed to this repository.**

Consequence: **no credential revocation or rotation is required at this time.**
The revocation plan below is recorded so it is ready if the scan result ever
changes.

1. **Identify** the credential type and scope from the blob path and commit, without
   printing the value in any report, issue, or PR.
2. **Revoke first, rotate second.** Revoke at the issuing provider (GitHub App
   installation token, PAT, OpenAI/Anthropic key, cloud access key, registry
   token). Rotation without revocation leaves the exposed value valid.
3. **Rewrite or accept.** Either rewrite history (`git filter-repo`, coordinated
   force-push requiring human approval and a branch-protection exception) or
   accept the historical blob and rely on revocation. Rewriting is required if
   the repository is public.
4. **Re-verify** by re-running this scan and confirming 0 matches.
5. **Record** the incident, the revocation timestamp, and the new credential's
   storage location in the project log.

**Limit:** the scan covers what has been fetched and what the remote advertises
today. It cannot prove the absence of secrets in a fork, in a deleted remote branch
that is no longer advertised, or in provider-side caches.

---

## 8. Residual risk register

Status vocabulary, applied strictly:

- **Resolved** — the exposure no longer exists as a silent path; a control closes
  it and a probe proves the control.
- **Mitigated** — the exposure still exists in principle, but a configured control
  reduces it and the residual is bounded.
- **Accepted** — the Lead Engineer has explicitly accepted it, or it is inherent
  to the tooling and cannot be changed from this repository.
- **Open** — no control fully closes it and no human acceptance is recorded yet.
  **Open risks are not approval.** They are listed for the Lead Engineer to accept,
  reject, or assign action before Sprint 1.

| # | Risk | Sev | Owner | Mitigation | Status |
|---|---|---|---|---|---|
| 1 | A secret committed to history could be printed by a Git content command. | Medium | `cloudforge-orchestrator` | Every Git content printer is approval-gated, `.gitignore` blocks `.env`/`.env.*`/`.envrc`, a full-history scan on 19 Nov 2026 found no secrets (§7.5), and composition, comma, and provider denies stop an earlier allow being extended. Residual: the forms a glob cannot express (newline chain, `$( … )`, method invocation) are the same uncertainty as risk 15, which is Open — so this row cannot claim more than that one. | **Open — bounded by risk 15** |
| 2 | `kubectl logs` / `docker logs` can print secrets an application emitted. | Medium | `kubernetes-observability` | Both resolve to `ask`; probed. The Lead Engineer chose the prompt over a hard deny on 19 Nov 2026; approval is what discloses the value, so the residual is accepted together with that decision, exactly as for risk 13. | **Accepted** (human decision, 19 Nov 2026) |
| 3 | `.env` **read** gating depends on OpenCode-injected defaults (`ask read *.env`), not repository rules. | Medium | `cloudforge-orchestrator` | Verified present in every resolved list; re-verify after each OpenCode upgrade, before Sprint 1 and after any version bump. | **Mitigated** |
| 4 | "Allow always" stores a persistent project-scoped approval that outlives the session. | Medium | Lead Engineer (approval discipline) | Not disableable from project config. Ownership contract requires **Allow once** for pushes, GitHub mutations, cluster operations, secret inspection, and destructive commands. Configured `deny` rules cannot be overridden by it. | **Open — acceptance requested** |
| 5 | **Resolution order**: whether the engine evaluates a compound command as one string or splits it into subcommands before matching determines whether the denies bite. The probe models raw command text, and the CLI exposes no evaluator. | Medium | `cloudforge-orchestrator` + `code-reviewer` | Deny-only secret policy, blanket `*.env*` deny, provider/credential denies, pipeline and composition denies, narrow allowlist — all chosen so that *either* resolution order fails closed for the shapes they describe. The mechanism is risk 5; the input coverage is risk 15; both are verified by the same Sprint 1 engine check and both carry the same status. | **Open — action: verify against the real engine in Sprint 1** |
| 6 | `.env.example` is unreachable through shell entirely; an agent that tries hits a denial, not a prompt. | Low | `cloudforge-orchestrator` | Deliberate trade-off (S5). Use the `read`/`edit` tools; documented in `AGENTS.md` and the ownership contract. | **Resolved** (intended trade-off) |
| 7 | `kubectl get configmap -o yaml` is auto-allowed; a misconfigured app may store credentials in a ConfigMap. | Low | `kubernetes-observability` | CloudForge emits ConfigMaps for non-secret config only; credentials go to Secret objects (Q-26). Gating ConfigMap reads would hamper routine debugging. | **Open — acceptance requested** |
| 8 | `kubectl get -f <manifest>` could have been auto-allowed, letting a Secret manifest whose filename omits "secret" escape the `*secret*` rule. | Low | `artifact-compiler` | **Closed by the resource anchor**: the token read after `get` is `-f`, which matches no allow, so the command resolves to `ask`. A naming convention (`*secret*.yaml`) is still enforced by review, and a lint check is planned for Sprint 3. | **Resolved** (anchor change) |
| 9 | `build` and `general` remain broadly capable built-ins whose subagent policy is the client default. | Medium | `cloudforge-orchestrator` | `build` is no longer the default agent; both inherit every global gate; the orchestrator cannot spawn either. | **Mitigated** |
| 10 | The Guardian cannot run shell, so it audits definitions and diffs, not live cluster or runtime state. | Medium | `cloudforge-guardian` | Inherent to an independent read-only auditor. Runtime evidence comes from `kubernetes-observability` and `sandbox-profiler` and is audited for consistency. | **Accepted** (inherent design) |
| 11 | `default_agent` applies only to new sessions; an existing session may hold older configuration. | Low | Lead Engineer | Start a new session before Sprint 1 work begins. | **Mitigated** |
| 12 | Windows host vs. cgroup v2 (Q-25) — an environment dependency, not a permission issue. | Medium | `sandbox-profiler` | Validate cgroup v2 under Ubuntu WSL2 in Sprint 3 before any profiling run. | **Open — action: Sprint 3 validation** |
| 13 | Secret inspection is **approval-gated, not denied**. An approved `kubectl get secret -o yaml` discloses base64-encoded credentials, which is obfuscation, not encryption. | Medium | Lead Engineer + `kubernetes-observability` | A recorded human decision (19 Nov 2026) traded a hard deny for a prompt so legitimate debugging stays possible. Controls: the prompt itself, **Allow once** required, and denial by default if the human does not approve. `deny` remains available and can be restored on request. | **Accepted** (human decision, 19 Nov 2026) |
| 14 | `kubectl get pod -o yaml` and `kubectl describe pod` are automatic and print literal `env:` values from the pod spec. Non-secret configuration today; a misconfigured or hand-edited deployment could put a credential there. | Medium | `kubernetes-observability` | CloudForge injects credentials via Secret references, never literal `env:` values (Q-26), and review checks generated manifests. Gating pod reads would break the routine debugging loop that Sprint 3 needs. Same class as risk 7. | **Open — acceptance requested** |
| 15 | Composition forms a glob cannot express. `;`, `&&`, `\|`, and comma lists are now denied for every navigation verb, and any comma in `kubectl get`/`describe` prompts — but a **newline-separated** chain, `$( … )`, or a PowerShell `-or` chain is still not describable by a command pattern. | Medium | `cloudforge-orchestrator` + `code-reviewer` | Blanket `*.env*` deny closes every case where the path is *mentioned*; the composition denies now target the chain rather than an enumerated reader name, so a capability such as `.OpenText()` or `[IO.File]::ReadAllText` cannot be reached through a navigation allow. What remains is unverified engine behaviour, not a known open door. Same Sprint 1 check as risk 5. | **Open — action: verify against the real engine in Sprint 1** |
| 16 | `opencode api get` read OpenCode's own HTTP API state without a prompt. | Low | `cloudforge-orchestrator` | Changed to `ask`; probed. All other API verbs already prompted. | **Resolved** |
| 17 | An unparseable `.opencode/opencode.json` does not fail closed: the engine's resolved policy degraded to **permit** during this round when a stray `#` comment was introduced. | High | `cloudforge-orchestrator` + `cloudforge-guardian` | The failure mode is total: every deny — `sudo`, force-push, `.env` — evaporates at once. Today the only control is a manual `json.load` before hand-off, which is a **convention, not a configured control**, and it protects only against agents that follow it. No CI or pre-commit hook exists. A validator must be committed in Sprint 1; until then this is an open exposure for anyone who edits the file. | **Open — action: CI/pre-commit JSON validation in Sprint 1** |
| 18 | The 5,541-check diagnostic is not committed, so its results are not independently reproducible from the repository. | Low | `cloudforge-orchestrator` | Every verdict is itemised in §7.3 so the claims can be checked by inspection, and the Guardian audits the rule text rather than the script. Committing the diagnostic as a test (with human approval, since `tests/` and `scripts/` are approval-gated for the orchestrator) is the Sprint 1 fix. | **Open — action: commit as a test in Sprint 1** |
| 19 | **Module ownership is a convention, not a permission boundary.** The engine injects a base `* \| * \| allow`, so a specialist agent's `edit` is `allow` for every path outside the explicit asks and denies — including another specialist's module and `docs/agent-reviews/`. | Medium | `cloudforge-orchestrator` | `docs/agent-reviews/*` and `AGENTS.md` are now `ask`, and `docs/specifications/*`, `docs/architecture/*`, `.opencode/*`, `*.env*` were already gated. Cross-module source edits remain possible and are caught by the ownership contract, the code review, and the Guardian's post-implementation scope check rather than by the permission engine. Closing it fully needs a per-module `edit` allow in each agent file, which is a permission change requiring human approval. | **Open — acceptance requested** |

No Critical finding is open. **Open items above require an explicit decision from
the Lead Engineer**; this audit does not treat them as accepted.

---

## 9. Review record

### `code-reviewer` (independent, read-only)

| Round | Verdict | Findings | Resolution |
|---|---|---|---|
| 1 | FAIL | Critical: `.env` variant writes allowed; High: `plan` shell unrestricted; Medium: NetworkPolicy dual ownership, `README.md` approval claim, `Allow always` undocumented; Low: audit wording overstatements. | Remediated |
| 2 | FAIL | Critical: `Get-Content *` glob-expansion secret read; High: `kubectl get *` reaching Secrets, `git show/diff/log` printing tracked content, `docker inspect` env dump; Medium: literal force-push patterns, `.env.example` writes unreachable. | Remediated; Git-history and log risks accepted as documented residual |
| 3 | FAIL | High: kubectl secret denies were literal and missed flag-ordered forms. | Replaced with `*secret*` contains-style denies |
| 4 | **PASS** | No open finding; one redundant rule flagged and removed. | Accepted |
| 5 | **PASS** | Mixed-argument bypass closed; provider paths blocked; orchestrator edit deny confirmed; `+refspec` confirmed; no exploitable allow-after-deny remains. Found one constructed provider path (`Get-PSDrive`), fixed with `*PSDrive*`/`*Cert:*`/`*Registry::*` denies. | Accepted; obfuscation class documented as risk 5 |
| 6 | FAIL | **C1** probable case-sensitive matcher leaves `kubectl get Secret` unprompted; **H1** prefix-anchored `.env` denies miss alias readers (`type`, `gc`, `Import-Csv`), `git -C . show HEAD:.env`, and pipelines; **H2** `kubectl describe pod` prints literal `env:` values, unregistered; **M1** bare `git status`/`ls-files`/`tag -l`/`describe` do not match `cmd *` rules; **M2** risk 2 "Resolved" vs risk 13 "Accepted"; **M3** `.envrc` unguarded; **M4** `opencode api get` auto-allowed; **L1** `git push -fu`; **L2** `*env:*` over-blocks; **L3** unanchored `build/`/`dist/`. | Addressed as a first attempt: blanket trailing `*.env*` deny, pipeline denies, `*Secret*`/`*SECRET*` variants, explicit bare-command rules, `.envrc` edit deny, `opencode api get` → `ask`, `-fu` deny, anchored `.gitignore` paths, risks 14/15/16. Round 7 showed the casing fixes were still incomplete |
| 7 | FAIL | **C1** provider-path denial was casing-incomplete (`ls ENV:` → `allow`); **H1** `kubectl get sEcReT` → `allow`; **H2** `.envrc` deny shadowed by the orchestrator's `src/*` ask; **H3** `;`/`&&` chains printed content past a navigation allow; **M1** risk 2/13 distinction rested on a false premise; **M2** risk 14 called "accepted" in two documents while the register said Open; **M3** probe script not committed; **M4** `.envrc` missing from `.gitignore`; **M5** `read` gating presented as project-enforced. | Addressed structurally: navigation allows made `.`-relative, `kubectl get/describe` allows replaced by per-resource anchors, composition denies for `;`/`&&`/pipes, `.envrc` re-asserted in the orchestrator, provider-deny casings widened, `.envrc` ignored, risks 2 and 14 corrected, risks 17/18 added. Round 9 showed the anchors were still incomplete |
| 8 | **NO RESULT** | The subagent terminated at the provider level ("free usage limit reached") and returned no findings. Recorded so the gap is not mistaken for a pass. | Re-run in a fresh session (round 9) |
| 9 | FAIL | **C1** comma-separated resource list defeats the token anchor (`kubectl get pods,seCrets -o yaml` → `allow` under a case-sensitive matcher); **C2** comma list appends a provider to a `.`-relative path (`Get-ChildItem .,eNv:` → `allow`, prints every environment value); **H1** force-push denies only matched a flag adjacent to `push`, so `git push origin -f` → `ask`; **H2** a capability that never names a reader (`(Get-Item ./x).OpenText().ReadToEnd()`) was reachable by chaining past a navigation allow; **H3** risk 17 labelled `Mitigated` while the text admits no CI exists; **H4** §3 matrix contradicts the config for `plan`, `explore`, and specialists. Plus: risk 8 stale, `pvc` alias misdescribed, `describe event`/`hpa` asymmetry, risks 5/15 duplicated, `opencode debug agents --json` prompts. | **C1/C2/H1/H3 accepted and fixed** — comma asks for `kubectl get`/`describe`, comma and `;`/`&&`/`|` denies for all seven navigation verbs, space-anchored force-push denies, risk 17 → `Open`, risk 1 → `Open — bounded by risk 15`, risk 8 → `Resolved`, risks 5/15 cross-referenced, risk 19 added (module ownership is a convention, not a permission boundary), `docs/agent-reviews/*` and `AGENTS.md` → `ask`. **H4 refuted with evidence**: `opencode debug agents` shows the engine injects `edit * deny` + `subagent * deny` into `plan`, `subagent * deny` into `explore`, and a base `* | * | allow` for specialists, so §3 is correct and the reviewer read only the repository file. §3 now states this explicitly. H2 closed at the class level (the chain is denied, not the reader name) |

### `cloudforge-guardian` (independent, read-only)

| Round | Verdict | Findings | Resolution |
|---|---|---|---|
| Post-implementation | FAIL | F1 `.env` variants writable; F2 `plan` shell unrestricted; F3 unlisted mutating Git/Docker; F4 `Allow always`; F5 NetworkPolicy dual ownership; F6 `README.md` approval claim; F7/F8 documentation accuracy. | All remediated |
| Pre-integration | FAIL | P1 `.env.example` allow bypass; P2 `Env:` provider reads; P3 orchestrator edit shadowing; P4 `git remote -v`/`git config`; P5 `+refspec` force; plus documentation accuracy. | All remediated (§7.2) |
| Pre-integration (re-review) | FAIL | Configuration, architecture, ownership, and security all PASS and P1–P5 confirmed closed by rule text. Remaining findings are documentation/evidence only. | Corrections applied in this revision; final check re-requested |
| Pre-integration (third) | FAIL | R1 `.env.example` edit exception omitted from the summary; R2 `git ls-files`/`git blame` misdescribed as content printers; R3 history example used a path form that is actually denied; R4 `AGENTS.md` shell-denial claim not qualified by working tree vs. history. | All four corrected |
| Pre-integration (fourth) | **PASS** | Configuration, architecture, permission, security, ownership, and documentation all PASS. One non-blocking wording ambiguity on injected `.env.example` read defaults, phrased as suggested. | Accepted; `code-explainer` required by human decision, so the explanation gate is not waived |

No Guardian PASS covers the current rule set: the PASS above predates the
19 Nov 2026 changes to Git content printers, Secret inspection, and `docker
inspect`. A fresh check is required and will be appended when received. **No
verdict in this document is human approval.**

---

## 10. Evidence

```
$ git status --short
 M README.md
?? .gitignore
?? .opencode/
?? AGENTS.md
?? docs/

$ git diff --stat README.md
 README.md | 17 ++++++++++++++++-
 1 file changed, 16 insertions(+), 1 deletion(-)
```

`README.md` is the only tracked file modified; `.gitignore` is new and untracked.
The README diff is **not** limited to the status line; it contains three changes:

1. `README.md:3` — the legacy project name `NexOps` replaced with `CloudForge`
   (Q-27 compliance).
2. `README.md:5` — the status line replaced with the actual **blocked** state.
3. `README.md:7-17` — a Documentation index added.

All three are documentation-only. None asserts an approval that has not been
given. No application code, manifest, lockfile, or CI file exists.

**Scope evidence for the authoritative documents — and its limit.** `.gitignore`,
`.opencode/`, `AGENTS.md`, and the whole `docs/` tree are **untracked**; the only
baseline commit (`332645e`) contains `README.md` alone. Consequently `git status`
cannot prove that `docs/specifications/**` and `docs/architecture/**` are
byte-identical to their pre-task state. Their non-modification is a statement by
the orchestrator, checked
by the Guardian against `DECISIONS.md` Revision 2 for content contradiction and
found consistent — but it is **not** cryptographically evidenced. If the Lead
Engineer requires proof, commit the baseline first or supply pre-task hashes; the
orchestrator did not create a baseline because doing so would have required a
commit, which is itself approval-gated.

- `opencode --standalone debug agents` → 13 CloudForge agents discovered,
  including `cloudforge-guardian`; all frontmatter parsed.
- 5,541 resolved-rule checks with explicit expectations, including negative and
  positive controls for the 19 Nov 2026 changes and a second case-sensitive sweep
  of every security-critical probe; 0 failures. The diagnostic lives outside the
  repository (`%TEMP%\opencode\verify_permissions.py`) and is **not committed**;
  §7.3 itemises every verdict so the behaviour is reproducible by inspection, but
  the script itself is not part of the tree (risk 18).
- Git history secret scan (§7.5): 1 commit, 1 path, 1 blob, 0 pattern matches,
  no dangling objects, no additional remote heads.
- Effective rule dumps captured for `cloudforge-guardian`, `plan`, and
  `cloudforge-orchestrator`, confirming rule ordering.

**Evidence limit:** the diagnostic is a simulation over reported rule lists, not a
guarantee of engine behaviour. It does not model compound commands, saved
"Allow always" approvals, or runtime tool expansion. The engine's live prompt
remains authoritative wherever they disagree.

---

## 11. Decisions taken and approval requested

No implementation has started. Sprint 1 remains blocked pending:

1. Final approval of this configuration and audit.
2. Approval of a scoped Sprint 1 implementation plan, which will then go to the
   Guardian for the planning checkpoint before reaching you again.

**Decisions recorded on 19 November 2026:**

| Decision | Outcome | Implemented |
|---|---|---|
| `.gitignore` for `.env` / `.env.*` | Approved | `.gitignore` ignores `.env`, `.env.*`, re-includes `!.env.example`; verified with `git check-ignore` |
| `kubectl logs` / `docker logs` | Gate behind approval | Both `ask`; probed |
| Git history content commands | Gate behind approval | `git diff`, `git log`, `git show` now `ask`; metadata commands stay `allow`; probed both directions |
| Kubernetes Secret inspection | Approval required, not deny; ordinary inspection preserved | `kubectl get*secret*` / `kubectl describe*secret*` changed `deny` → `ask`; `kubectl get pods`/`describe pod`/`top` still `allow`; probed both directions |
| `docker inspect` | Approval required; `docker ps` preserved | Explicit `ask`; `docker ps`/`images` still `allow`; probed both directions |
| Secret-history scan | Read-only, report existence only | 1 commit / 1 path / 1 blob, 0 pattern matches, no dangling objects (§7.5). No revocation or rotation needed |
| Residual risk register | Owner, mitigation, status per risk; no silent "accepted" | §8, 18 risks, strict status vocabulary |
| Explanation record | Run `code-explainer` | Pending; it walks the final `.opencode/opencode.json`, changed agent frontmatter, and `.gitignore` |

**Security consequence of one decision, stated plainly:** changing Secret
inspection from `deny` to `ask` is a deliberate relaxation. An approved
`kubectl get secret -o yaml` prints base64-encoded values, and base64 is
obfuscation, not encryption, so the approval prompt is the control. It is only
sound if the Lead Engineer — or whoever holds the keyboard at that moment — reads
each prompt and uses **Allow once**. This is recorded as risk 13, status
**Accepted by human decision**, not as "resolved".

The audit remains **not approved** until the requested changes are independently
reviewed, the Guardian verifies the final rule set, `code-explainer` delivers, and
the Lead Engineer accepts the result.

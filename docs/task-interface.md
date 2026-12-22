# The Runway task interface

One command surface over every ecosystem in this repository. Any coding agent and any human with a shell
uses the same commands; nothing on the required path depends on a particular vendor's tooling.

> This document is the command reference. The repository **contract** — the organizing principle, the
> dependency rules, the public surfaces and the decision procedure for "where does a change of kind X go" —
> is [`AGENTS.md`](../AGENTS.md). Read that first; this is the detail it points at.

Start with `make help`.

## Two front doors, one implementation

| Surface | Use it when |
|---|---|
| `make <command>` | You are a human, or the exit code does not matter. Discoverable, tab-completes. |
| `./run <command>` | **The exit code matters** — automation, agents, CI branching. |

Both dispatch to the same scripts and accept the same modifiers, so a command copied from this document
behaves identically either way. The split exists for one reason: **GNU make reports exit code `2` for any
failed recipe**, so it physically cannot pass the documented exit codes through. `make check` on a rule
violation exits `2`, not `1`. `./run check` exits `1`. Prefer `./run` in anything that reads the code.

`./run` with no arguments prints the command list.

## Commands

### `make help`
Lists every command, read from the `Makefile` itself so the two cannot drift.

### `make doctor`
Reports whether this machine can build, test and verify the repository. Never mutates anything. Exits `3`
when something required is missing, naming what and why. Optional tooling (Docker, the `task` binary) is
reported as absent rather than as a failure.

### `make bootstrap`
Prepares a clean clone. Idempotent — safe to re-run. Writes only to git-ignored paths:

- creates `users.db` **as an empty file**. `docker-compose.yml` bind-mounts it; if it does not exist, Docker
  creates a *directory* at that path and the backend fails with an error that points nowhere near the cause;
- creates `data/` for per-user Taskwarrior storage;
- creates `.env` with a **freshly generated** `JWT_SECRET` when absent — never the placeholder from
  `.env.example`, because a working default signing key is exactly the problem Step 11 exists to fix;
- provisions `backend/.venv` (via `uv` when present, otherwise `python3 -m venv` — see ADR 0002) and installs
  `backend/requirements.txt`;
- runs `npm ci` in `frontend/`.

### `make check`
The fast local gate. Run it before every commit. Runs the `check` profile at **full scope** and must
complete inside its runtime budget.

### `make verify`
The authoritative mergeability gate: a green `verify` is the definition of "mergeable". Runs the `verify`
profile at full scope, including everything `check` runs. **`check` never substitutes for `verify`.**

### `make rebuild-verify`
Clean deterministic rebuild and equivalence validation of the index layers. *Implemented in Step 5.*

### `make test`
Runs the focused test suite for the changed scope. *Implemented in Step 3.*

### `make map`
Locates a symbol or file and reports the unit that owns it, with the evidence class of every match.

```sh
./run map task_runner
```

### `make impact`
Reports what breaks if a file changes: direct and transitive dependents, the **public surfaces connected to
it — including the MCP tool names that would break** — the tests that protect it, and the files in the blast
radius with no import-derived test protection.

```sh
./run impact backend/app/services/task_runner.py
```

### `make flow`
Shows the end-to-end path from a public surface down to a file — route → handler → service → adapter.

### `make similar`
Finds where something like this is already solved. Lexical, over code symbols, files, ADRs, rules and
routes. Every candidate is labelled `SEMANTIC_MATCH` and carries the caveat that it is a suggestion, never
an authoritative relationship.

### `make violations`
Reports unit dependencies that `architecture.toml` does not allow, with the file and line of each import
that proves it. **Descriptive only** — Step 8 turns this into an enforced gate.

### `make mcp`
Serves the index over MCP on stdio (JSON-RPC). Same query layer as the CLI, same facts — `RULE-IDX-004`
proves it on every run.

### `make index`
Builds or refreshes the repository knowledge graph. *Implemented in Step 5.*

### `make brief`
Generates a Change Impact Brief for the working diff, pre-filled from the index: owning units, applicable
contracts, governing decision records, affected public surfaces and their MCP tools, known dependents,
protecting tests, changed files with no import-derived protection, relevant blind spots, and the base
revision. The fields that require intent — requested outcome, delivery pattern, intended scope, behaviour
change — are emitted as explicit TODO markers rather than guessed, so an unfinished brief looks unfinished.

Print it, read it, then save it into `docs/briefs/`. `RULE-DOC-004` checks that every reference in the
result resolves.

```sh
./run brief                          # against the merge base with origin/main
./run brief --base HEAD              # uncommitted work only
./run brief --paths backend/app/routers/gtd.py
./run brief --json                   # the same facts, unrendered
```

Exits `4` when the index is stale, because the answer would have been unreliable, and `2` when nothing has
changed against the base.

### `make scaffold`
Creates a new unit that is conformant to the structure, the boundary rules and the gate **by
construction**: one command, then `./run verify` is green with nothing edited by hand.

```sh
./run scaffold KIND=backend-feature  NAME=reports
./run scaffold KIND=frontend-feature NAME=reports
```

`NAME` must match `^[a-z][a-z0-9]*(_[a-z0-9]+)*$` — it becomes a Python module, a URL segment, a unit id
and a Vue component name, and that is the set of strings that is safe in all four.

**`KIND=backend-feature`** emits a router, a service, a models module and both test tiers, and registers
the slice as a unit:

| It writes | So that |
|---|---|
| `backend/app/routers/<name>.py` | one real `GET /<name>`, guarded by `get_current_user` |
| `backend/app/services/<name>_service.py` | the logic is reachable without a client |
| `backend/app/<name>_models.py` | the shapes live with the feature, not in the shared DTO kernel |
| `backend/tests/unit/test_<name>.py` | the slice is covered — a new module with no tests moves total coverage toward the `RULE-TEST-003` floor |
| `backend/tests/container/test_<name>.py` | the module is proven present in the shipped image |
| a `be/feature/<name>` unit in `architecture.toml` | `RULE-ARCH-001` has an edge list to check it against — one that withholds `be/adapters/task` |
| a line in `rules/route-guards.toml` | `RULE-SEC-001` passes; a route the booted app serves with no declared guard fails the gate, wherever it is declared |
| the REST route count in `AGENTS.md` | `RULE-DOC-001` checks the REST count against the index and the MCP count against `ops/surfaces/mcp-tools.json`; a new route moves the REST count, and the MCP count only if its tag is on the allowlist (ADR 0037) |

**`KIND=frontend-feature`** emits a view, its pure logic module and a vitest file, registers an `fe/<name>`
unit whose edges allow `fe/shared` and `fe/layout` only, and adds the SPA route. There is no second test
tier here: the frontend has one, by decision (ADR 0007, `RISK-TEST-004`).

Both then finish the job the way a hand-written change has to: `make fix`, `./run surfaces --update` for the
snapshots the new route moves, a `git add` of everything written — **the index reads `git ls-files`, so an
unstaged file does not exist as far as ownership and the counted claims are concerned** — and a fan-in
baseline raised in `ops/structure-baseline.toml` if the new unit pushed one over. That last one is a
ratchet being raised by a generator, which is why it lands in the diff with a dated line naming the command
that moved it. Review it.

It refuses rather than overwrites: an existing unit id or an existing target file exits `2` and changes
nothing. A missing or unknown `KIND` or `NAME` also exits `2`.

**What it does not do.** It does not design the feature, it does not write the Change Impact Brief
(`./run brief` pre-fills one; the fields that need intent stay TODO), and it does not commit.

**Removing one again** is `git checkout` plus `rm`, because every edit it makes is to a tracked file and
every addition is a new file. By hand, in a tree with other work in flight: delete the generated files,
delete the unit block and the `allowed_edges` block between the `generated feature` markers in
`architecture.toml`, remove the unit id from the `to` lists it was added to, undo the router mount, the
guard line and the two counts, then `make fix` and `./run surfaces --update`.

### `make fix`
Applies every deterministic, semantics-preserving repository-owned fix: `ruff` import order, safe lint fixes
and formatting for the backend, `eslint --fix` for the frontend. Tool-owned and generated files are repaired
by running this, never by hand-editing — a hand-edit produces a diff the tool undoes on its next run.

### `make grant-admin`
Promotes an account to admin directly in a database, bypassing the API. The escape
hatch for an instance that has ended up with no administrator. `--role user` demotes, but never the last
admin: that is refused with exit `1`, in one `BEGIN IMMEDIATE` transaction with the check after the write
(REV-002, brief 0068).

```sh
./run grant-admin --db /opt/services/runway/users.db uli
```

`--db` has no default on purpose: this writes to a live database, so the path should be a deliberate
keystroke. It does not create accounts — register first. Exits `2` when the account does not exist and `3`
when the database cannot be opened or the change fails in it (a write lock held past the 5 s busy timeout,
a file without a `users` table), with nothing changed; `1` only when the change would remove the last admin. See [`docs/security.md`](security.md).

### `make surfaces`
Reports drift in the protected public surfaces, and with `--update` rewrites the snapshots in `ops/surfaces/`.

```sh
./run surfaces              # report drift
./run surfaces --update     # accept it, then commit the diff
```

Five surfaces are snapshotted: the served OpenAPI schema, the **runtime-observed** MCP tool list, the
migrated database schema (with the schema version it reached), the Taskwarrior template, and the SPA routes and localStorage keys — the keys
read from the `declareKey` inventory in `frontend/src/shared/browserStorage.js`, the only file that
touches storage, and from any literal `localStorage` call (ADR 0050). Environment
variables are cross-checked against `README.md` instead of snapshotted — `RULE-SURF-002` fails when a
documented variable is unread or a read variable is undocumented.

The database schema is also built the way production got it. `RULE-SURF-005` creates a database from every
historical baseline in `backend/tests/fixtures/schema_history/`, runs `init_db()` on it, and fails when the
result means something different from a fresh database — a column, default, `CHECK`, index, trigger or the
schema version (brief 0073, ADR 0047). A schema change is a step in `VERSIONED_MIGRATIONS` in
`backend/app/database.py`; editing a `CREATE` statement alone is exactly what this rule catches.

Updating a snapshot is not a way around the rule; it is the rule working. The diff is what makes a
public-surface change something a human commits rather than something that happens.

`--update` also rewrites `ops/skill-release.json`, the release record of the Claude skill, and refuses to
when the skill changed without a raised version — see [The Claude skill](#the-claude-skill).

### `make lock`
Regenerates `backend/requirements.lock` and `backend/requirements-dev.lock` from the `.txt` files, with
artefact hashes. Requires `uv`.

The `.txt` files are the intent — nine direct dependencies pinned exactly. The `.lock` files are the
closure: every transitive dependency with its hashes, which is what the images install with
`--require-hashes`, so a substituted artefact is refused rather than trusted. Run this after changing a
`.txt`; `RULE-DEP-004` fails if a lock is missing or unhashed.

`RULE-DEP-005` fails when the two disagree: a direct dependency whose `.txt` pin is not the version its
lock installs, one the `.txt` declares and the lock lacks, one the lock still installs as a direct
dependency after the `.txt` dropped it, or a `.txt` line that is not an exact `==` pin. The image installs
the lock, so a bump to the `.txt` alone — the shape of every Dependabot pip pull request — changes nothing
that ships. The rule turns that no-op into a red gate; `./run lock` on the same branch turns it green.

### `make decay-review`
Runs the recurring agent-readiness decay review and writes verifiable evidence of the run.

```sh
./run decay-review              # run it, write the evidence, stage it
./run decay-review --no-write   # report only: writes nothing, stages nothing, rebuilds nothing
./run decay-review JSON=1       # the evidence record itself, on stdout
```

Six diagnostics, described in [The decay review](#the-decay-review) below. It reports; it does not judge —
exit `0` means the review ran, whatever it found. Exit `4` means the index was stale and nothing was
measured, because four of the six diagnostics read it.

The normal mode writes `ops/decay-review.json`, appends a line to `ops/decay-history.jsonl`, stages both and
rebuilds the index. Staging is for the same reason `make scaffold` stages: the index reads `git ls-files`,
so an unstaged file is invisible to it. **What to commit stays a decision.**

## Exit codes

Every command uses the same codes. They are part of the interface: automation may depend on them.

| Code | Meaning |
|---|---|
| `0` | Success. |
| `1` | **Rule violation.** A checked-in rule failed. The message names the rule id and points at the section that explains it. |
| `2` | **Needs input.** A required value is missing. The message names each missing field and how to supply it. |
| `3` | **Tooling or environment problem.** A prerequisite is missing or unusable, or the command is not implemented yet. Nothing was verified. |
| `4` | **Stale index.** The index is older than the working tree; the answer would have been unreliable. |

`1` and `3` are different failures and must not be conflated: `1` means the repository is wrong, `3` means
the machine is.

**These codes reach you only through `./run`.** `make` collapses every failure to `2`. This is a limitation
of `make`, not a choice — see ADR 0001.

## Machine-readable output

Pass `JSON=1` to any command to get a single JSON object on stdout. Both surfaces accept it:

```sh
./run check JSON=1      # exit code preserved
make check JSON=1       # identical output, exit code collapsed to 2 on failure
```

A `check` or `verify` run reports its profile, scope, elapsed time, budget, counts, and every finding with
its rule id, message, contract reference and fix command.

`RULE-TI-003` enforces that this stream is *only* the JSON object. A check that prints a friendly summary
without honouring JSON mode corrupts it for every machine consumer while the human output still looks
perfect — two such bugs reached CI before the rule existed.

## The resolved execution plan

Pass `PLAN=1` to `check` or `verify` to see exactly what would run, and why, without running it:

```sh
make check PLAN=1
make verify PLAN=1 JSON=1
```

**Scope selection is currently trivial: both profiles run at full scope.** No affected-target selection is
applied, so a green run is never weakened by a selection heuristic. At this repository's size full-scope
execution is fast enough that selection would add risk without buying time. The re-open trigger is recorded
in `docs/plan/phase-0-2.md` §2.1: `verify` exceeding 10 minutes, or `check` exceeding 3.

## Runtime budgets

`tools/checks/budgets.conf` declares a budget per profile, measured on every run and enforced by
`RULE-GATE-001`. A slow gate gets bypassed, which is worse than no gate — it teaches contributors that green
is optional. Raising a budget means raising it there, saying why in a decision record, and doing both in the
same commit.

## Adding a check

One file and one line:

1. write `tools/checks/<name>.sh` — source `tools/lib.sh`, call `fail_rule <RULE-ID> "<message>"` for each
   violation, exit `1` if any fired;
2. add `<name>` with its profiles to `tools/checks/profiles.conf`;
3. add the rule to `rules/ledger.yaml` with its class, its check, its negative fixture and its `contract:`
   pointer;
4. add an arm to `tools/fixtures/negative.sh` that constructs a real violation and watches the gate go red.

Steps 3 and 4 are not optional, and `RULE-GATE-002` now checks that they were both done: the ledger says
which rules name `tools/fixtures/negative.sh` as their fixture, and every one of them has to be observed
failing in the same run. A rule that quietly stops being exercised is the untested shell call the whole
conformance suite exists to prevent.

The `contract:` pointer is not documentation about the rule. `fail_rule` reads it and prints it as the
`why:` line of the failure, so it is the one moment a rule gets to teach the reader the part of the contract
they just violated — which makes a pointer at a heading that has since been renamed worse than none, because
it still prints and still looks authoritative. `RULE-DOC-005` resolves every one of them: the file must
exist, and where an `#anchor` is given, the file must carry a heading that produces it. Where the rule has a
deterministic repository-owned repair, `fix:` names the exact command, and `make fix` is that command for
everything the tools own — formatting, safe lint fixes and the index.

## Repository hygiene

`RULE-HYG-001` and `RULE-HYG-002`. `.env`, `users.db` and `data/` are bind-mounted from the production host.
This is a public repository, so tracking any of them publishes live credentials and user data irreversibly.
They must stay untracked, and `.gitignore` must cover them so it cannot happen by accident.

## Toolchain

`RULE-TI-002`. `tools/versions.env` is the single source of truth for the declared runtime versions, and the
Dockerfiles must agree with it. It is what `make bootstrap` provisions against, so disagreement means every
local environment is quietly wrong about what production runs.

## The service must be able to start

`RULE-DEP-001`. `python -c 'import app.main'` — no server, no database, no Docker.

This rule exists because the situation it forbids actually happened. `fastapi-mcp 0.3.3` requires
`mcp>=1.6.0` with no upper bound; `mcp 2.0.0` changed `Server.__init__`, so every image built after that
release contained a backend that raised before uvicorn bound a port. The image built, the registry push
succeeded, the deploy job went green, and the service was down. See ADR 0004.

Transitive dependencies are still not pinned as a whole — Step 14 owns that. This rule is what makes the
gap survivable meanwhile.

### Changing frontend dependencies

After any change to `frontend/package.json`, regenerate the lockfile with:

```sh
tools/npm-lock.sh
```

Development happens on whatever Node you have; CI and the frontend image build on the version in
`tools/versions.env`. **npm majors do not agree on lockfile contents** — npm 11 omits the optional
`@esbuild/*` platform packages that npm 10 then reports as *"Missing from lock file"*, so `npm ci` fails in
CI while every local command succeeds. This script writes the lockfile using the same npm that will later
read it.

CI catches the mismatch (that is how it was found), but only after a push.

## Formatting, linting and types

`RULE-FMT-001`, `RULE-LINT-001`, `RULE-LINT-002`, `RULE-TYPE-001`.

| Ecosystem | Tools | Config |
|---|---|---|
| `backend` | `ruff` (format + lint), `mypy` | `backend/pyproject.toml` |
| `frontend` | `eslint` + `eslint-plugin-vue` (`flat/essential`) | `frontend/eslint.config.js` |

Run `make fix` first — it repairs everything deterministic. What remains needs a decision.

Rule selections are deliberately modest, and ADR 0003 records why plus the trigger to widen them. Dev tools
are pinned exactly (`backend/requirements-dev.txt`): a gate whose tools float is a gate whose verdict changes
without anyone changing code.

**Suppressions are not free.** Every `# noqa` and `# type: ignore` must correspond to an entry in
`rules/waivers.yaml` — either a `scheduled_remediation` carrying an owner, a risk, a mitigation and an
expiry, or a reviewed `justified_suppression` explaining why the finding is a false positive. Step 9 makes
that correspondence a gate check. Suppressing a finding silently is the one thing that turns a lint gate into
theatre.

## Tests

`RULE-TEST-001`, `RULE-TEST-002`, `RULE-TEST-003`. Two tiers, split at the Taskwarrior boundary (ADR 0006).

| Tier | Where | Needs | Profile |
|---|---|---|---|
| backend unit | `backend/tests/unit` | nothing — Taskwarrior is faked at `task_runner._run` | `check`, `verify` |
| backend container | `backend/tests/container` | Docker, x86_64, the real `task` binary | `verify` |
| frontend logic | `frontend/tests` | nothing — pure modules, no jsdom, no mounting | `check`, `verify` |

```sh
./run test              # both, where they can run here
./run test unit         # the fast tier
./run test container    # the real-binary tier
```

Everything above the `_run` seam executes for real in the unit tier: argv construction, validation, routing,
error mapping. The container tier covers what only the binary can answer — urgency from the checked-in
coefficients, the storage format, and **cross-tenant isolation**, which rests entirely on three environment
variables handed to a subprocess.

The fake models what the GTD lists depend on, and nothing more (ADR 0036): a clock (`FakeTaskCLI(now=...)`,
the same instant the fixture hands to `task_service._now`), three date forms stored in Taskwarrior's UTC basic
format, **virtual waiting** (a pending task whose `wait` is after `now` is `status:waiting` / `+WAITING` and no
longer `status:pending`, yet exports "pending"), the project filters (`project:` none, `project:X` prefix,
`project.is:X` exact), `-word` as a tag exclusion, and the refusals Taskwarrior answers with exit code 2. Every
one of those claims is pinned against the binary in `tests/container` (`TestWhatTheFakeClaims`,
`TestListSemantics`); a filter it does not know still raises.

The container tier **cannot run on arm64**: archlinux publishes no arm64 image and `pacman` fails under
emulation. The check says so and passes; CI is x86_64 and runs it for real (`RISK-TEST-001`).

Coverage is a **ratchet**, currently a 90% floor against 96% actual. Raise it when coverage rises; never
lower it to make a change fit.

The frontend tier covers `src/shared/` — the context-tag and filtering rules that produced every frontend
defect this repository has shipped. Rendering, routing and gestures are deliberately untested
(`RISK-TEST-004`, ADR 0007).

The backend tiers are **characterization** tests: they pin current behaviour *including its defects*. Six defects are
asserted as-is and labelled in place with the step that will change them. A test failing after an
intentional change is the point — it makes the behaviour change visible in the diff.

## The index

`RULE-IDX-001`, `RULE-IDX-002`. A queryable, evidence-bearing model of the repository.

```sh
make index          # rebuild (every build is a clean build)
make fix            # also rebuilds it, along with every other deterministic repair
```

Any change to a tracked file — including a document — makes the index stale, because ADRs, rules and
contracts are nodes in it. `make fix` rebuilds it, which is why that is the documented first response to a
gate failure.

**A new file is invisible to the index until `git add`.** The index reads `git ls-files`, which is the right
definition of "the repository" but means a local `verify` can pass while CI fails on the same commit — CI
sees the file, your working tree does not. `git add` early.

`index/graph.jsonl` is the canonical export — JSON Lines, versioned, documented in `index/schema.md`.
It and `index/state.json` are **generated and git-ignored**; the extractors, schema, `index/manifest.toml`
and `architecture.toml` are checked in. `make bootstrap` builds it, so a clean clone has one.

**Every fact carries an evidence class** — `STATIC_CONFIRMED`, `CONFIG_CONFIRMED`, `CONTRACT_DECLARED`,
`RUNTIME_OBSERVED`, `SEMANTIC_MATCH` or `UNKNOWN`. Nothing is asserted without one, and a heuristic is never
promoted to a confirmed fact. Test protection is never inferred from a file name: a `TESTED_BY` edge exists
only where a test *imports* what it protects.

**The index is descriptive; `architecture.toml` is normative.** An edge the index found never legitimises a
dependency the contract forbids — and the first build found exactly that, reporting a
`be/routers → be/adapters` dependency that `architecture.toml` does not allow.

Six blind spots are declared up front rather than discovered later, including Taskwarrior's internals, MCP
tool-name derivation, and the deploy host's compose file. See `index/schema.md`.

### Qualification

`RULE-IDX-003`. `tools/index/tests/` decides whether the index may be trusted — installation is not proof of
compliance. 27 assertions covering: required languages and mechanisms are indexed (including Vue SFCs, the
gap that ruled out SCIP); direction is preserved; every fact carries a declared evidence class and static
code edges carry a source location; impact and flow queries return known facts **and** the blind spots
relevant to them; missing test protection is reported explicitly; and declared facts are never dressed up as
parsed ones.

Three negative fixtures run the extractors over synthetic inputs and prove that unsupported mechanisms
surface as `UNKNOWN` rather than as invented edges — a dynamic `import()`, a template-only component, and an
unparseable file.

**Test protection is import-derived.** Every router in this repository is tested through the FastAPI
`TestClient`, so no test imports it and no `TESTED_BY` edge exists. Absence of an edge therefore means *no
import-derived protection*, **not** *untested* — declared as `BLIND-TEST-001` rather than papered over with
a naming convention.

### Querying it

```sh
./run map <symbol|path>        # where is it, which unit owns it
./run impact <path>            # what breaks, which surfaces, which tests
./run flow <path>              # end-to-end path from a public surface
./run similar <term>           # where is this already solved (SEMANTIC_MATCH)
./run violations               # unit dependencies architecture.toml forbids
./run mcp                      # the same queries over MCP on stdio
```

**Every answer carries its own uncertainty**: repository revision, index revision, freshness, coverage, and
the blind spots relevant to *that* answer. A stale index makes the CLI exit `4` and stamps the answer
`ANSWER MAY BE WRONG` — an answer that hid its own unreliability would be worse than no answer, because it
would be believed.

`RULE-IDX-004` proves the CLI and the MCP server return the same facts, evidence classes, revisions,
freshness and blind spots. Presentation differs; facts cannot.

## Boundaries

`RULE-ARCH-001`, `RULE-ARCH-002`, `RULE-ARCH-003`. `architecture.toml` declares the units, their owners and
the dependencies between them; the checker compares that against what the index actually found.

```sh
./run violations     # the same facts, reported rather than enforced
```

| Rule | Fails when |
|---|---|
| `RULE-ARCH-001` | a unit depends on one `architecture.toml` does not permit, reported with the file and line that prove it |
| `RULE-ARCH-002` | a **new** cycle appears between units — or a declared cycle is resolved but left declared, which is the ratchet |
| `RULE-ARCH-003` | fan-in exceeds `ops/structure-baseline.toml` |

**A single high fan-in is never a failure by itself.** A shared kernel, a composition root and a single HTTP
egress are all *meant* to be depended on, and four of them are allowlisted by design. What the baseline
catches is a value **growing** — a module quietly becoming the thing everything needs before anyone decided
it should be. Raising a number is allowed; doing it silently is not.

**A new cycle always fails.** Two cycles are declared today, `CYCLE-001` and `CYCLE-002`, both caused by one
design decision: `AppShell` reads the tasks and auth stores directly instead of receiving what it displays.
Each carries an owner and a teardown path, and the ratchet fails if either is fixed but left declared.

## The Claude skill

`RULE-SURF-003`, `RULE-SURF-004`, `RULE-TEST-005`, all in `tools/checks/skill.sh`.
[`integrations/claude/`](../integrations/claude/README.md) is a Claude Code plugin with one skill, `runway`,
that drives this server over MCP, and one SessionStart hook that says when a review is due
([ADR 0041](adr/0041-the-plugin-ships-a-review-reminder.md)). It is a consumer of the public surface that
ships from this repository, so the gate holds it to that surface. Why it lives here:
[ADR 0035](adr/0035-the-skill-lives-with-the-api-it-drives.md).

| Rule | Fails when |
|---|---|
| `RULE-SURF-003` | a route in the skill's operation table (`references/conventions.md`, "Which operation for what") is not in `ops/surfaces/openapi.json`, or an `mcp__runway__…` name anywhere under `integrations/claude/` is not in `ops/surfaces/mcp-tools.json`. A line containing "if present" is exempt: that is how the skill names an operation a newer server may have |
| `RULE-SURF-004` | anything under `integrations/claude/skills/` or `integrations/claude/hooks/` changed and `version` in `integrations/claude/.claude-plugin/plugin.json` did not rise. Plugin users receive an update only when the version changes |
| `RULE-TEST-005` | `integrations/claude/install.sh` fails its test: it must install the committed state of a ref and never an uncommitted edit, answer `--check` with 0 or 1, refuse a symlinked target with 73, and fail on an unknown ref with 66. Or `integrations/claude/hooks/runway-summary.sh` fails `tests/hook_test.sh`: it must stay silent without `RUNWAY_URL`/`RUNWAY_API_KEY`, on any HTTP or parse error and when nothing is due, and print exactly one line of counters — no task or project name, no key — when a review is due |

`RULE-SURF-004` compares against `ops/skill-release.json` — the released version and a hash of `skills/`
**and `hooks/`**, which is what a plugin update delivers — rather than against a git base, so it gives the
same answer in CI, locally and in the fixture sandbox. To ship a skill or hook change: raise `version`
(patch for wording, minor for a new mode or a newly used operation, major when older servers stop working),
then `./run surfaces --update`, and commit both. The same hash is served by `GET /api/skill` from the
running image, so the post-deploy check can compare a deployment against this record.

**The hook's contract.** `hooks/runway-summary.sh` runs from `hooks/hooks.json` on `SessionStart`, calls
`GET /api/gtd/summary` for the counters and `GET /api/gtd/review` for the records, each with `curl -m 2`
and the key in a header, and prints at most one line: a review is due when no daily review has been
recorded in the last 24 hours and the inbox, overdue, due-today or follow-up counters are non-zero, or when
the weekly review is older than ten days. Both ages are durations between UTC instants — the record is UTC
and the summary's `today` is the server's local day, and a hook that slices a day out of one and compares
it against the other reminds the user of a review they finished an hour ago. It reads the review route
rather than the summary's own `last_review` because reviews are stored per scope and a shell command has no
repository scope to ask about: the newest record of each kind, in any scope, is the one that counts.
Everything else — no `RUNWAY_URL`, no `RUNWAY_API_KEY`, no `curl`, no `python3`, any HTTP error on either
route, a body that is not the summary, nothing due — is silence and exit 0. It prints counters only; `stalled_projects` is the one field with names in it and the
hook never reads it, so the line is safe in a repository whose sessions are logged.

**When a GTD API change lands, the skill changes in the same commit**: drop the matching "if present" or
"older servers cannot" caveat, add the operation to the table, extend the permission allow-list in
`references/setup.md`, and raise the version. Installation and updates for users:
[`integrations/claude/README.md`](../integrations/claude/README.md).

## Gate conformance

`RULE-GATE-002`. `tools/fixtures/negative.sh` constructs a genuine violation of every executable rule and
requires the gate to go red. It runs as part of `verify`.

Each fixture executes inside a throwaway copy of the **current working tree**, with the toolchains symlinked
rather than copied, so it never mutates the tree you are working in and is safe to run with uncommitted
changes in flight.

It reports two numbers, and they are not the same number:

```
  57 fixture arm(s) passed, 0 failed
  47 of 50 executable rules proven able to fail; 3 declare no automated fixture (…)
```

Several rules have more than one arm — `RULE-OPS-001` is proven twice, once for the subprocess and once for
an egress call — so the arm count runs ahead of the rule count. Until Step 16d only the arm count was
printed, and every document downstream read it as the rule count; the difference had already been used as an
argument against adding an arm. The second line is the claim this rule actually makes, and the suite fails
when a rule that declares an automated fixture is not observed failing.

**Three rules declare no automated fixture, and say so in the ledger rather than being silently absent:**
`RULE-TEST-002` needs Docker and an x86_64 host the offline sandbox does not have (`RISK-TEST-002`);
`RULE-GOV-001` needs a live GitHub to drift from, and its three drift scenarios were constructed by hand
(`RISK-GOV-003`); and `RULE-GATE-002` is the suite itself, so an arm for it would have to make the suite
fail from inside itself (`RISK-GATE-001`).

This is the rule that makes the others trustworthy: a gate component nobody has watched fail is not a rule,
it is a shell call, and it is worse than nothing because it is believed.

## The decay review

`RULE-GOV-002`. Every other rule here asks *"is this change allowed?"*. The decay review asks *"is the gate
still worth trusting?"* — a question no individual green run can answer, because rot leaves every check
green. A baseline that only ever rises has stopped being a ratchet. A waiver whose expiry is three weeks out
is a decision nobody has made. An index whose extractors drifted answers confidently and wrongly.

`./run decay-review` runs six diagnostics:

| Diagnostic | What it measures | What it cannot see |
|---|---|---|
| **cycles** | the declared cycle inventory, new cycles, cycles still declared after being resolved, and the trend against the previous review | cycles *inside* a unit — `architecture.toml` declares no structure below unit level |
| **hubs** | every fan-in baseline in `ops/structure-baseline.toml`, split by who raised it: a comment naming a repository command is machine-raised (`RISK-ARCH-001`), prose is human-raised, nothing at all is unattributed (`RISK-ARCH-002`) | allowlisted files, which have no baseline at all; and the attribution itself, which is read from a comment nothing enforces |
| **co-change** | file pairs that change together across a unit boundary, over a 365-day window, ignoring commits touching more than 15 files. Pairs where both sides are governance artefacts are marked explained — the meta-rule *requires* them to move together | correlation is not coupling, and it says nothing about files that change rarely |
| **expiries** | every dated exception in `rules/waivers.yaml` and `rules/shims.yaml`, with days remaining, warning at 93 days — three review periods, so a warning is seen at least twice before `RULE-RULE-002` or `RULE-SEC-002` stops the gate | an exception that was never registered. There is **no quarantine inventory** in this repository; the cycle inventory is the ratchet that occupies that role, and it carries a teardown path rather than a date |
| **index-quality** | node, edge, file and blind-spot counts, the evidence-class histogram, edge kinds, and tracked files belonging to no unit | whether the extractors are right — every number is produced by the thing being measured |
| **cold-agent-change-reduced** | the decision procedure of [`AGENTS.md`](../AGENTS.md) §2 run end to end for one change request, from a cold index load, with twelve assertions inside a six-query, five-second budget | the agent. See below |

### The reduced Cold-Agent Change Test

What is reduced is the agent, not the index. The test runs one change request — *add a field to the response
of the task-update endpoint* — through locate-the-owner, read-the-scoped-contract, assess-the-blast-radius
and find-the-protecting-tests, and asserts the facts a change of that shape needs: the owning unit, the
connected public surfaces and their MCP tool names, an end-to-end path from a route to the adapter, the
dependents of the shared kernel, that every answer carries an index revision and a freshness verdict and its
own blind spots, and that **no authoritative edge carries a guessed evidence class**.

It does **not** run a session. So it cannot show that an agent queried the index instead of grepping
(`RISK-DOC-001`), cannot compare the answers against a `grep`/manual baseline, cannot judge whether the
contract was read or the right Delivery Pattern chosen, and covers one request where the full test covers
three. It also runs on this machine's toolchain rather than a cold one. All of that is Step 16d.

### The evidence, and how to check it yourself

`ops/decay-review.json` carries the repository revision, the index revision, the CI run id **or a recorded
reason for its absence**, every executed check with its findings, the result, and `report_sha256` over all
of it. `ops/decay-history.jsonl` carries one summary line per review, which is where the trend comes from.

The evidence is built to be recomputed rather than trusted. Two commands do it:

```sh
# 1. the hash covers every field except itself
python3 -c 'import hashlib,json;d=json.load(open("ops/decay-review.json"));h=d.pop("report_sha256");print(h==hashlib.sha256(json.dumps(d,sort_keys=True,separators=(",",":")).encode()).hexdigest())'

# 2. the revision it claims is one this branch actually contains
git merge-base --is-ancestor "$(python3 -c 'import json;print(json.load(open("ops/decay-review.json"))["repo_revision"])')" HEAD && echo ok
```

`tools/checks/decay-freshness.sh` runs exactly those two, plus a schema check and the date arithmetic. **It
reads the evidence and never `AGENTS.md`**: the contract may display the date of the last review, but a
contract that is the *source* of that date is a document asserting its own freshness, which is the failure
the rule exists to prevent.

**Period: monthly, overdue at 45 days.** `.github/workflows/decay-review.yml` runs on the 1st of each month
and is an adapter — it checks out, bootstraps, runs the command, pushes what it wrote to a branch and opens an issue
with the link that opens the pull request; **the review counts once a person has merged it**. The 14-day slack
between due and overdue is deliberate: `RULE-GOV-002` runs in `verify`, which gates the deploy, and a
governance rule that turns one failed cron run into a production blocker is a rule that gets switched off.
Red means the *schedule* is broken, not that a run was late.

`RULE-GOV-002` is in the `verify` profile only. An overdue review is not something a contributor can fix in
the tree they are working in — the fix is to run a review and commit its evidence, which is a separate act —
and a `check` that fails on every machine for a reason unrelated to the change in front of it is how a fast
gate stops being run at all.

## Known gaps at this step

> **Rewritten 2026-08-30.** Everything below this line described the repository as it stood at Step 2, and
> most of it had been false for weeks: it claimed there was not a single test here, and that an expired
> waiver could not fail the gate. Both were fixed in Steps 3 and 9 and nobody came back to this section.
> Prose does not have a checker — `RULE-DOC-001` verifies `AGENTS.md`, not this file, and no decay
> diagnostic can see a paragraph that quietly stopped being true. Recorded as `RISK-DOC-004`.

- The commands marked *implemented in Step N* exit `3` with a message naming that step. They do not pretend
  to succeed. `rebuild-verify` is the only one left.
- The root contract is `AGENTS.md`, and `RULE-DOC-001` checks every factual claim in it against the actual
  repository — paths, commands, identifiers and the counted public-surface claims. **This file is not
  checked that way.**
- **A green `verify` does not mean the application is correct.** It means 45 rules held, the backend and
  frontend suites passed, the index is current and qualified, no boundary or public surface moved
  unannounced, and that 42 of those 45 rules were separately proven able to fail on a constructed
  violation while the other three declared, in the ledger, why they cannot be. This paragraph said 47 until
  the Step 16d audit, because it was quoting the fixture *arm* count as a rule count. What a green run does
  not cover is stated in [the threat model](threat-model.md), section by section, as *enforced* versus
  *asserted*.
- **The gate's own Python is not linted, formatted or type-checked** (`RISK-GATE-002`). ruff covers
  `backend/app`, `backend/tests` and `tools/index`; mypy covers `backend/app` alone. The ten check
  implementations under `tools/checks/` and the five command implementations under `tools/` are outside
  both — the programs that decide whether a change is mergeable are held to a lower standard than the
  application they judge.
- **The container tier does not run on arm64** (`RISK-TEST-001`), so a local `verify` on Apple silicon
  skips the only tests that exercise the real Taskwarrior binary and the cross-tenant isolation boundary.
  CI runs them. A green local run is weaker than a green CI run, and this is the difference.
- **Coverage is a floor, not a target** (`RULE-TEST-003`). It sits below the current figure deliberately —
  a ratchet that tracks the exact number turns every unrelated refactor into a coverage failure.
- Frontend dependency vulnerabilities and the licence policy are handled as of Step 14; see
  [`policy/licenses.yaml`](../policy/licenses.yaml) and `RULE-DEP-002`.




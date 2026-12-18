#!/bin/sh
# Negative fixtures: construct a genuine violation of every executable rule and confirm
# the gate goes red.
#
# Correct execution is not evidence that a gate works. A check that silently passes on a
# real violation is worse than no check, because it is believed. This is how each rule
# earns the word "executable" in rules/ledger.yaml.
#
# Every fixture runs inside a throwaway copy of the CURRENT WORKING TREE, so the tree you
# are working in is never mutated and the suite is safe to run from the verify profile
# with uncommitted changes in flight. The toolchains are symlinked rather than copied.
set -eu
. "$(dirname -- "$0")/../lib.sh"

cd "$REPO_ROOT"

command -v tar >/dev/null 2>&1 || { printf '  tar is required\n' >&2; exit "$EX_TOOLING"; }

# These fixtures assert on human-readable gate output. If the caller is running the gate
# in JSON mode, that setting must NOT reach the sandboxed runs, or every assertion below
# would match against a JSON object that omits the human text and silently report that
# nothing can fail — the worst possible false negative for a conformance suite.
RUNWAY_JSON=
RUNWAY_PLAN=
export RUNWAY_JSON RUNWAY_PLAN

SANDBOX=$(mktemp -d)
trap 'rm -rf "$SANDBOX"' EXIT INT TERM

# Copy the working tree, excluding what is large, secret, or must not be shared.
tar -cf - \
	--exclude=./.git \
	--exclude=./.env \
	--exclude=./data \
	--exclude=./backend/.venv \
	--exclude=./frontend/node_modules \
	--exclude=./frontend/dist \
	. 2>/dev/null | (cd "$SANDBOX" && tar -xf -)

# Symlink the toolchains: the checks need them, copying them would dominate the runtime.
# The repository's own .gitignore lists these paths with a trailing slash, which matches
# directories but NOT symlinks — so without these extra entries `git add -A` below would
# track them and repo-hygiene would (correctly) fail on the sandbox itself. Ignored paths
# also survive `git clean -fd`, which reset() relies on.
printf '\n# fixture sandbox: toolchains are symlinked in\nbackend/.venv\nfrontend/node_modules\n' \
	>>"$SANDBOX/.gitignore"
ln -s "$REPO_ROOT/backend/.venv" "$SANDBOX/backend/.venv"
ln -s "$REPO_ROOT/frontend/node_modules" "$SANDBOX/frontend/node_modules"

# repo-hygiene reads `git ls-files`, so the sandbox needs its own index.
(
	cd "$SANDBOX"
	git init -q
	git add -A
	git -c user.email=fixture@localhost -c user.name=fixture commit -q -m baseline
)

# The sandbox is a fresh git repository with its own tracked-file set, so it needs its
# own index — the parent's state.json hashes a different list of files.
(cd "$SANDBOX" && python3 tools/index/build.py >/dev/null 2>&1) || true

pass=0
fail=0

# Which RULE ids an arm has actually been observed failing on. The two counts are not the
# same number and were reported as if they were until Step 16d: several rules have more
# than one arm, so "47 arms passed" was being read as "47 rules are proven". Coverage is
# the claim RULE-GATE-002 makes, so coverage is what gets checked at the end.
COVERED=$(mktemp)
trap 'rm -rf "$SANDBOX"; rm -f "$COVERED"' EXIT INT TERM

# record_rule <rule-id> — note that an arm proved this rule able to fail.
record_rule() { printf '%s\n' "$1" >>"$COVERED"; }

# reset — restore the sandbox to its pristine committed state between fixtures.
reset() {
	(cd "$SANDBOX" && git reset -q --hard && git clean -qfd)
}

# expect_red <label> <check-script> <rule-id> — run ONE check in the sandbox and require
# it to exit 1 naming the given rule.
expect_red() {
	label=$1
	script=$2
	want=$3
	set +e
	out=$(cd "$SANDBOX" && RUNWAY_FINDINGS="" "./$script" 2>&1)
	rc=$?
	set -e
	if [ "$rc" -eq "$EX_RULE" ] && printf '%s' "$out" | grep -q "$want"; then
		printf '  PASS  %-18s %s went red\n' "$label" "$want"
		pass=$((pass + 1))
		record_rule "$want"
	else
		printf '  FAIL  %-18s expected exit %s naming %s, got exit %s\n' \
			"$label" "$EX_RULE" "$want" "$rc" >&2
		printf '%s\n' "$out" | sed 's/^/          /' >&2
		fail=$((fail + 1))
	fi
	reset
}

# expect_code <label> <check-script> <expected-exit> <needle> — for rules whose documented
# exit code is not 1. A stale index exits 4 (EX_STALE_INDEX) by design: the answer would
# have been unreliable, which is a different failure from a rule violation.
expect_code() {
	label=$1
	script=$2
	want_code=$3
	want=$4
	set +e
	out=$(cd "$SANDBOX" && RUNWAY_FINDINGS="" "./$script" 2>&1)
	rc=$?
	set -e
	if [ "$rc" -eq "$want_code" ] && printf '%s' "$out" | grep -q "$want"; then
		printf '  PASS  %-18s exit %s, %s\n' "$label" "$want_code" "$want"
		pass=$((pass + 1))
		record_rule "$want"
	else
		printf '  FAIL  %-18s expected exit %s matching %s, got exit %s\n' \
			"$label" "$want_code" "$want" "$rc" >&2
		printf '%s\n' "$out" | sed 's/^/          /' >&2
		fail=$((fail + 1))
	fi
	reset
	(cd "$SANDBOX" && python3 tools/index/build.py >/dev/null 2>&1) || true
}

# Sanity: the pristine sandbox must be green, or every result below is meaningless.
if ! (cd "$SANDBOX" && ./run check >/dev/null 2>&1); then
	printf '  the sandbox is not green before any fixture ran — aborting\n' >&2
	(cd "$SANDBOX" && ./run check 2>&1 | sed 's/^/          /') >&2
	exit "$EX_RULE"
fi

# --- RULE-HYG-002 — a secret-bearing path loses its .gitignore coverage ------
grep -v '^users.db$' "$SANDBOX/.gitignore" >"$SANDBOX/.gitignore.new"
mv "$SANDBOX/.gitignore.new" "$SANDBOX/.gitignore"
expect_red "HYG-002" "tools/checks/repo-hygiene.sh" "RULE-HYG-002"

# --- RULE-HYG-001 — a credential-shaped file gets tracked --------------------
(cd "$SANDBOX" && touch deploy_key.pem && git add -f deploy_key.pem)
expect_red "HYG-001" "tools/checks/repo-hygiene.sh" "RULE-HYG-001"

# --- RULE-TI-001 (a) — a command exists but is undocumented ------------------
printf '\nsmoke: ## Undocumented on purpose\n\t@./run smoke\n' >>"$SANDBOX/Makefile"
expect_red "TI-001/undoc" "tools/checks/task-interface.sh" "RULE-TI-001"

# --- RULE-TI-001 (b) — the reference documents a command that does not exist -
printf '\n### `make teleport`\nNot a real command.\n' >>"$SANDBOX/docs/task-interface.md"
expect_red "TI-001/ghost" "tools/checks/task-interface.sh" "RULE-TI-001"

# --- RULE-TI-002 — declared runtime version disagrees with the Dockerfile ----
sed 's/PYTHON_VERSION=3.13/PYTHON_VERSION=3.14/' "$SANDBOX/tools/versions.env" \
	>"$SANDBOX/tools/versions.env.new"
mv "$SANDBOX/tools/versions.env.new" "$SANDBOX/tools/versions.env"
expect_red "TI-002" "tools/checks/toolchain-pinning.sh" "RULE-TI-002"

# --- RULE-FMT-001 — Python that the formatter would rewrite ------------------
printf '\n\ndef   badly_formatted( x ):\n      return      x\n' >>"$SANDBOX/backend/app/config.py"
expect_red "FMT-001" "tools/checks/py-format.sh" "RULE-FMT-001"

# --- RULE-LINT-001 — a lint violation the formatter would not catch ----------
printf '\nimport os\n' >>"$SANDBOX/backend/app/config.py"
expect_red "LINT-001" "tools/checks/py-lint.sh" "RULE-LINT-001"

# --- RULE-TYPE-001 — a genuine type error -----------------------------------
printf '\n\ndef takes_int(n: int) -> int:\n    return n\n\n\nWRONG = takes_int("not an int")\n' \
	>>"$SANDBOX/backend/app/config.py"
expect_red "TYPE-001" "tools/checks/py-types.sh" "RULE-TYPE-001"

# --- RULE-LINT-002 — a frontend lint violation ------------------------------
printf '\nconst neverUsed = 42\n' >>"$SANDBOX/frontend/src/composables/useScrollLock.js"
expect_red "LINT-002" "tools/checks/js-lint.sh" "RULE-LINT-002"

# --- RULE-DEP-001 — the application cannot be imported ----------------------
#
# The real incident this rule exists for: an unpinned transitive dependency shipped a
# breaking change, every fresh image contained a backend that raised on import, and the
# deploy pipeline reported success. Here the break is injected directly.
printf '\nraise ImportError("injected by the negative fixture")\n' >>"$SANDBOX/backend/app/main.py"
expect_red "DEP-001" "tools/checks/py-import.sh" "RULE-DEP-001"

# --- RULE-TEST-001 — a unit test fails --------------------------------------
cat >"$SANDBOX/backend/tests/unit/test_injected_failure.py" <<'BROKEN'
def test_injected_by_the_negative_fixture():
    assert False, "injected"
BROKEN
expect_red "TEST-001" "tools/checks/py-test-unit.sh" "RULE-TEST-001"

# --- RULE-TEST-003 — coverage falls below the floor -------------------------
#
# Adding a large block of unreachable code drops the ratio without breaking a test, which
# is exactly the shape of the regression this rule is meant to catch.
{
	printf '\n\ndef never_called_by_any_test() -> int:\n'
	i=0
	while [ "$i" -lt 400 ]; do
		printf '    if %s > 10**9:\n        return %s\n' "$i" "$i"
		i=$((i + 1))
	done
	printf '    return 0\n'
} >>"$SANDBOX/backend/app/config.py"
expect_red "TEST-003" "tools/checks/py-test-unit.sh" "RULE-TEST-003"

# --- RULE-TEST-004 — a frontend logic test fails ----------------------------
cat >"$SANDBOX/frontend/tests/injected_failure.test.js" <<'BROKEN'
import { describe, expect, it } from 'vitest'

describe('injected by the negative fixture', () => {
  it('fails on purpose', () => {
    expect(true).toBe(false)
  })
})
BROKEN
expect_red "TEST-004" "tools/checks/js-test.sh" "RULE-TEST-004"

# --- RULE-IDX-001 — the index goes stale when a source changes --------------
printf '\n# staleness probe\n' >>"$SANDBOX/backend/app/config.py"
expect_code "IDX-001" "tools/checks/index-fresh.sh" 4 "RULE-IDX-001"

# --- RULE-IDX-002 — a non-deterministic build -------------------------------
#
# Injects an unsorted iteration into the export, which is the realistic way this breaks:
# nothing looks wrong, the graph is simply different every run and therefore untrustworthy.
python3 - "$SANDBOX/tools/index/model.py" <<'PATCH'
import pathlib
import sys

# Iterating a set of strings, NOT a reversed list: reversal is still deterministic and
# would pass. CPython randomises string hashing per process, so set order differs between
# two separate builds — which is exactly how this bug appears in the wild.
p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "for n in sorted(self.nodes.values(), key=lambda n: n.id)"
assert old in t, "fixture target not found in model.py"
p.write_text(t.replace(old, "for n in (self.nodes[i] for i in set(self.nodes))"))
PATCH
expect_red "IDX-002" "tools/checks/index-deterministic.sh" "RULE-IDX-002"

# --- RULE-IDX-003 — a broken extractor ---------------------------------------
#
# Inverts the direction of every import edge. Nothing errors, the graph is the same size,
# and every "who depends on this?" answer is now backwards — which is exactly why
# direction is asserted rather than assumed.
python3 - "$SANDBOX/tools/index/extract_python.py" <<'PATCH'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = """                            "IMPORTS",
                            f"file:{rel}",
                            f"file:{target.relative_to(root)}","""
new = """                            "IMPORTS",
                            f"file:{target.relative_to(root)}",
                            f"file:{rel}","""
assert old in t, "fixture target not found in extract_python.py"
p.write_text(t.replace(old, new))
PATCH
expect_red "IDX-003" "tools/checks/index-qualified.sh" "RULE-IDX-003"

# --- RULE-IDX-004 — the two adapters diverge --------------------------------
#
# Drops the blind spots from the MCP answer only. The facts still look right, the CLI is
# unaffected, and an agent querying over MCP silently loses the uncertainty attached to
# every answer — which is the divergence that would matter most and be noticed least.
python3 - "$SANDBOX/tools/index/mcp_server.py" <<'PATCH'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "    return fn(graph, target)"
new = """    answer = fn(graph, target)
    answer["blind_spots"] = []
    return answer"""
assert old in t, "fixture target not found in mcp_server.py"
p.write_text(t.replace(old, new))
PATCH
expect_red "IDX-004" "tools/checks/index-parity.sh" "RULE-IDX-004"

# --- RULE-ARCH-001 — a forbidden unit dependency ----------------------------
#
# Reinstates the breach this step fixed: a router reaching past the service layer, and
# past its validation, straight into the Taskwarrior subprocess adapter.
printf '\nfrom app.services.task_runner import export_tasks  # noqa: F401\n' \
	>>"$SANDBOX/backend/app/routers/tasks.py"
(cd "$SANDBOX" && python3 tools/index/build.py >/dev/null 2>&1)
expect_red "ARCH-001" "tools/checks/boundaries.sh" "RULE-ARCH-001"

# --- RULE-ARCH-002 — a new cycle between units ------------------------------
#
# Makes a leaf import a router. Nothing breaks at runtime; the two units simply stop
# being independently understandable, which is what a cycle costs.
printf '\nfrom app.routers import tasks  # noqa: F401\n' >>"$SANDBOX/backend/app/models.py"
(cd "$SANDBOX" && python3 tools/index/build.py >/dev/null 2>&1)
expect_red "ARCH-002" "tools/checks/boundaries.sh" "RULE-ARCH-002"

# --- RULE-ARCH-003 — a hub grows past its baseline --------------------------
python3 - "$SANDBOX" <<'PATCH'
import pathlib
import sys

# Point three more files at an already-baselined hub, pushing its fan-in over the line.
root = pathlib.Path(sys.argv[1])
for name in ("admin", "auth", "projects"):
    target = root / "backend" / "app" / "routers" / f"{name}.py"
    target.write_text(target.read_text() + "\nfrom app.views_hub import thing  # noqa: F401\n")
hub = root / "backend" / "app" / "views_hub.py"
hub.write_text("thing = 1\n")
baseline = root / "ops" / "structure-baseline.toml"
baseline.write_text(baseline.read_text().replace("default_cap = 4", "default_cap = 2"))
PATCH
(cd "$SANDBOX" && git add -A >/dev/null 2>&1 && python3 tools/index/build.py >/dev/null 2>&1)
expect_red "ARCH-003" "tools/checks/boundaries.sh" "RULE-ARCH-003"

# --- RULE-HYG-003 — a deployment compose carries a literal secret -----------
# The checked-in production compose is safe only while its secrets are ${...} references.
# Replacing one with a literal is a one-token diff that publishes a live credential, so the
# gate has to be what notices. The first draft of this check found the violation and still
# exited 0 — fail_rule ran inside a pipeline subshell — which is exactly what this catches.
python3 - "$SANDBOX/ops/deploy/docker-compose.yml" <<'LEAKSECRET'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "JWT_SECRET=${JWT_SECRET}"
assert old in t, "the reference to replace was not found"
p.write_text(t.replace(old, "JWT_SECRET=a-literal-value-that-must-not-ship", 1))
LEAKSECRET
expect_red "HYG-003" "tools/checks/repo-hygiene.sh" "RULE-HYG-003"

# --- RULE-SEC-001 — a route loses its guard -------------------------------
# The failure this rule exists for: a guard is dropped and nothing notices, because the
# route still works — it just works for everybody now. Strip the admin dependency from a
# declared-admin handler and require the gate to say so.
python3 - "$SANDBOX/backend/app/routers/admin.py" <<'GUARDSTRIP'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "username: str = Depends(get_current_admin), db: Connection = Depends(get_db)\n"
assert old in t, "admin guard signature not found"
p.write_text(t.replace(old, "db: Connection = Depends(get_db)\n", 1))
GUARDSTRIP
expect_red "SEC-001" "tools/checks/route-guards.sh" "RULE-SEC-001"

# --- RULE-SEC-001 — a new route arrives with no guard decision -------------
python3 - "$SANDBOX/backend/app/routers/admin.py" <<'NEWROUTE'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
t += '\n\n@router.get("/undeclared")\nasync def undeclared_route():\n    return {}\n'
p.write_text(t)
NEWROUTE
expect_red "SEC-001-new" "tools/checks/route-guards.sh" "RULE-SEC-001"

# --- RULE-SEC-001 — a route arrives outside the routers package ---------------
# RISK-SEC-005, brief 0073: the checker used to glob backend/app/routers/*.py, so a route declared
# on the app object beside GET /health was invisible and the gate stayed green. The inventory is
# now the booted application; this arm is the one the old checker could not fail.
python3 - "$SANDBOX/backend/app/main.py" <<'OUTSIDEROUTE'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
t += '\n\n@app.get("/undeclared-beside-health")\ndef undeclared_beside_health():\n    return {}\n'
p.write_text(t)
OUTSIDEROUTE
expect_red "SEC-001-outside" "tools/checks/route-guards.sh" "RULE-SEC-001"

# --- RULE-SEC-001 — a WebSocket route arrives with no guard decision ----------
# Second review of brief 0073: the inventory keyed routes by HTTP method, and a WebSocket route has
# none and is not in the OpenAPI schema, so an unauthenticated `@app.websocket` was served and the
# gate stayed green. It must be declared as `WS <path>` like any other route.
python3 - "$SANDBOX/backend/app/main.py" <<'WSROUTE'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
t += '\n\n@app.websocket("/undeclared-socket")\nasync def undeclared_socket(websocket):\n    await websocket.accept()\n'
p.write_text(t)
WSROUTE
expect_red "SEC-001-ws" "tools/checks/route-guards.sh" "RULE-SEC-001"

# --- RULE-SEC-001 — a router-level guard is dropped --------------------------
# A guard can also be a dependency of the whole router, which no parameter default shows. Take the
# admin guard off one handler and put a user guard on the router instead: the route still requires
# a credential, just the wrong one, and only the resolved dependency tree says so.
python3 - "$SANDBOX/backend/app/routers/admin.py" <<'ROUTERGUARD'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "username: str = Depends(get_current_admin), db: Connection = Depends(get_db)\n"
assert old in t, "admin guard signature not found"
t = t.replace(old, "db: Connection = Depends(get_db)\n", 1)
old_router = 'APIRouter(prefix="/admin"'
assert old_router in t, "admin router declaration not found"
t = t.replace(old_router, 'APIRouter(dependencies=[Depends(get_current_user)], prefix="/admin"', 1)
if "get_current_user" not in t.split("router =")[0]:
    t = "from app.dependencies import get_current_user\n" + t
p.write_text(t)
ROUTERGUARD
expect_red "SEC-001-router" "tools/checks/route-guards.sh" "RULE-SEC-001"

# --- RULE-SEC-002 — a compatibility shim outlives its expiry -----------------
# The contract step of a migration is the one that gets skipped: the old shape keeps
# working, nothing fails, and "temporary" becomes permanent by default. Backdate the expiry
# and require the gate to notice.
python3 - "$SANDBOX/rules/shims.yaml" <<'EXPIRESHIM'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "expires: 2027-01-31"
assert old in t, "shim expiry not found"
p.write_text(t.replace(old, "expires: 2020-01-01", 1))
EXPIRESHIM
expect_red "SEC-002" "tools/checks/contract.sh" "RULE-SEC-002"

# --- RULE-ARCH-004 — subprocess escapes its choke point ---------------------
# The control in task_runner is worth nothing if a second module can call `task` directly.
# Import subprocess somewhere else in the application and require the gate to say so.
python3 - "$SANDBOX/backend/app/services/task_service.py" <<'ESCAPECHOKE'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
p.write_text("import subprocess  # a second door\n" + t)
ESCAPECHOKE
expect_red "ARCH-004" "tools/checks/boundaries.sh" "RULE-ARCH-004"

# --- RULE-SURF-001 — a public surface moves without its snapshot ------------
# The urgency coefficients in the Taskwarrior template are a behavioural contract: changing
# one re-orders every user's list. Change it and require the gate to notice.
python3 - "$SANDBOX/backend/taskrc_template.txt" <<'MOVESURFACE'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "urgency.user.tag.next.coefficient=15.0"
assert old in t, "urgency coefficient not found"
p.write_text(t.replace(old, "urgency.user.tag.next.coefficient=99.0", 1))
MOVESURFACE
expect_red "SURF-001" "tools/checks/surfaces.sh" "RULE-SURF-001"

# The S8 half (ADR 0050): a browser key declared in the storage inventory — the only place a
# key can come from since every storage call goes through it — must appear in the snapshot.
# Declare a new account-bound key and require the gate to notice.
python3 - "$SANDBOX/frontend/src/shared/browserStorage.js" <<'NEWSTORAGEKEY'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "  accountId: declareKey('accountId', CLASS.IDENTITY),\n"
assert old in t, "storage inventory entry not found"
p.write_text(t.replace(old, old + "  shadow: declareKey('shadowCache:{account}', CLASS.OUTBOX),\n", 1))
NEWSTORAGEKEY
expect_red "SURF-001-storage" "tools/checks/surfaces.sh" "RULE-SURF-001"

# --- RULE-SURF-005 — a CREATE statement edited instead of migrated -----------
# The drift RISK-SURF-001 was: a fresh database gets the new shape, a database that already has the
# table never sees it. Add a column to a CREATE, accept the snapshot (so RULE-SURF-001 is satisfied,
# as it was for seven months), and require the upgrade comparison to say so.
python3 - "$SANDBOX/backend/app/database.py" <<'EDITCREATE'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "    status TEXT NOT NULL CHECK (status IN ('active', 'on_hold', 'done')),\n"
assert old in t, "project_status CREATE not found"
p.write_text(t.replace(old, old + "    note TEXT DEFAULT '',\n", 1))
EDITCREATE
(cd "$SANDBOX" && backend/.venv/bin/python tools/surfaces.py --update >/dev/null 2>&1) || true
expect_red "SURF-005" "tools/checks/surfaces.sh" "RULE-SURF-005"

# --- RULE-SURF-002 — README documents a variable nothing reads --------------
# Exactly the PORT drift this rule was written for: an operator sets it and gets silence.
python3 - "$SANDBOX/README.md" <<'PHANTOMVAR'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "JWT_ALGORITHM=HS256"
assert old in t, "env block not found"
p.write_text(t.replace(old, "PHANTOM_SETTING=1\nJWT_ALGORITHM=HS256", 1))
PHANTOMVAR
expect_red "SURF-002" "tools/checks/surfaces.sh" "RULE-SURF-002"

# --- RULE-DEP-002 — a dependency's licence becomes forbidden ----------------
# Shipping strong copyleft inside a public container image carries source obligations onto
# everyone who redeploys it.
#
# This moves a licence the tree ACTUALLY uses into the forbidden list, rather than forging an
# installed package. The first version of this fixture wrote a fake dist-info into
# backend/.venv — which the sandbox SYMLINKS rather than copies, so it polluted the real
# developer environment and left a phantom GPL package behind. A fixture that mutates state
# outside the sandbox is a bug, not a test.
python3 - "$SANDBOX/policy/licenses.yaml" <<'FORBIDLICENCE'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
assert "\n  - MIT\n" in t, "MIT not in the allowed list"
t = t.replace("\n  - MIT\n", "\n", 1)          # stop allowing it
t = t.replace("forbidden:\n", "forbidden:\n  - MIT\n", 1)  # and forbid it
p.write_text(t)
FORBIDLICENCE
expect_red "DEP-002" "tools/checks/supply-chain.sh" "RULE-DEP-002"

# --- RULE-DEP-003 — a credential is committed -------------------------------
# The repository is public, so a pushed credential is disclosed and rotation is the only
# remedy. Catching it before the push is the whole value.
python3 - "$SANDBOX/backend/app/config.py" <<'LEAKCRED'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
p.write_text(p.read_text() + '\nAWS_KEY = "AKIA' + "IOSFODNN7EXAMPLB" + '"\n')
LEAKCRED
expect_red "DEP-003" "tools/checks/supply-chain.sh" "RULE-DEP-003"

# --- RULE-DEP-003 — one of this application's own API keys is committed ----
# Brief 0070: the hashed-key format `rwk_<16 hex>_<43-character secret>`. A real key pasted into
# a test or a README example is a working credential in a public repository. Built at run time,
# so this file holds no key-shaped literal of its own.
python3 - "$SANDBOX/README.md" <<'LEAKRUNWAYKEY'
import pathlib
import secrets
import sys

p = pathlib.Path(sys.argv[1])
key = "rwk_" + secrets.token_hex(8) + "_" + secrets.token_urlsafe(32)
p.write_text(p.read_text() + "\n    curl -H 'X-Api-Key: " + key + "' https://example.org/api/tasks\n")
LEAKRUNWAYKEY
expect_red "DEP-003-apikey" "tools/checks/supply-chain.sh" "RULE-DEP-003"

# --- RULE-DEP-004 — a base image floats -------------------------------------
# What ships must be a function of the commit, not the calendar. Unpin the runtime image.
python3 - "$SANDBOX/backend/Dockerfile" <<'UNPINIMAGE'
import pathlib
import re
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
t2 = re.sub(r"^FROM python:3\.13-slim@sha256:[0-9a-f]+", "FROM python:3.13-slim", t, count=1, flags=re.M)
assert t2 != t, "digest-pinned python base not found"
p.write_text(t2)
UNPINIMAGE
expect_red "DEP-004" "tools/checks/supply-chain.sh" "RULE-DEP-004"

# --- RULE-DEP-004 — a dependency install stops requiring hashes -------------
python3 - "$SANDBOX/backend/Dockerfile" <<'UNHASHDEPS'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "pip install --no-cache-dir --require-hashes -r requirements.lock"
assert old in t, "hashed install not found"
p.write_text(t.replace(old, "pip install --no-cache-dir -r requirements.txt", 1))
UNHASHDEPS
expect_red "DEP-004-hash" "tools/checks/supply-chain.sh" "RULE-DEP-004"

# --- RULE-DEP-005 — the intent file moves and the lock does not ---------------
# Exactly the shape of a Dependabot pip PR: one line of requirements.txt bumped, the lock the
# image installs untouched. Before this rule it passed `verify` and changed nothing that ships.
python3 - "$SANDBOX/backend/requirements.txt" <<'BUMPINTENT'
import pathlib
import re
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
# A version no lock can hold, so the arm keeps working whatever aiosqlite is pinned to.
t2 = re.sub(r"^aiosqlite==\S+", "aiosqlite==999.0.0", t, count=1, flags=re.M)
assert t2 != t, "aiosqlite pin not found"
p.write_text(t2)
BUMPINTENT
expect_red "DEP-005" "tools/checks/supply-chain.sh" "RULE-DEP-005"

# --- RULE-SURF-003 — the skill names a route the server does not have -----------
# The realistic break is a route renamed on the server with the skill still naming the old
# one. Reproduced as a row in the operation table that points nowhere.
printf '| a renamed route | gtd frobnicate (`gtd/frobnicate`) |\n' \
	>>"$SANDBOX/integrations/claude/skills/runway/references/conventions.md"
python3 - "$SANDBOX/integrations/claude/skills/runway/references/conventions.md" <<'ROUTE'
import pathlib
import sys

# Move the appended row into the "Which operation for what" table, where the rule looks.
p = pathlib.Path(sys.argv[1])
lines = p.read_text().splitlines()
row = lines.pop()
at = lines.index("## Status tags")
lines.insert(at - 1, row)
p.write_text("\n".join(lines) + "\n")
ROUTE
expect_red "SURF-003" "tools/checks/skill.sh" "RULE-SURF-003"

# --- RULE-SURF-003 — an MCP tool name nobody serves -----------------------------
# In the plugin README, outside skills/, so the arm does not also trip RULE-SURF-004.
printf '\nAllow `mcp__runway__no_such_operation_get`.\n' >>"$SANDBOX/integrations/claude/README.md"
expect_red "SURF-003-tool" "tools/checks/skill.sh" "RULE-SURF-003"

# --- RULE-SURF-004 — the skill changes and the version does not ----------------
printf '\nA sentence added without a version bump.\n' \
	>>"$SANDBOX/integrations/claude/skills/runway/SKILL.md"
expect_red "SURF-004" "tools/checks/skill.sh" "RULE-SURF-004"

# --- RULE-SURF-004 — a hook changes and the version does not --------------------
# The release hash covers hooks/ since ADR 0041, because a plugin update delivers the hook
# and nothing else does. A hook edit with the same version reaches nobody who installed the
# plugin — and, unlike stale skill text, a stale shell script is executed rather than read.
printf '\n# a comment added without a version bump\n' \
	>>"$SANDBOX/integrations/claude/hooks/runway-summary.sh"
expect_red "SURF-004-hooks" "tools/checks/skill.sh" "RULE-SURF-004"

# --- RULE-TEST-005 — the reminder hook stops being silent -----------------------
# Its whole promise is negative: nothing on screen unless a review is due. Here it announces
# itself before it has looked at anything, which is what a user would see at the top of every
# session in every repository. The version IS raised and the record refreshed, so this arm
# fails on the hook's behaviour alone and not on RULE-SURF-004 beside it.
python3 - "$SANDBOX/integrations/claude/hooks/runway-summary.sh" <<'CHATTY'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = 'set -u\n'
assert old in t, "the guard prologue was not found"
p.write_text(t.replace(old, 'set -u\nprintf "runway: checking your reviews\\n"\n', 1))
CHATTY
python3 - "$SANDBOX/integrations/claude/.claude-plugin/plugin.json" <<'BUMP'
import json
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
manifest = json.loads(p.read_text())
major, minor, patch = (int(part) for part in manifest["version"].split("."))
manifest["version"] = f"{major}.{minor}.{patch + 1}"
p.write_text(json.dumps(manifest, indent=2) + "\n")
BUMP
(cd "$SANDBOX" && backend/.venv/bin/python tools/checks/skill_surface.py --update >/dev/null)
expect_red "TEST-005-hook" "tools/checks/skill.sh" "RULE-TEST-005"

# --- RULE-TEST-005 — install.sh stops refusing a symlinked target ---------------
# The refusal that keeps ~/.claude from pointing into a working tree, deleted.
python3 - "$SANDBOX/integrations/claude/install.sh" <<'UNREFUSE'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = 'if [ -L "$TARGET" ]; then'
assert old in t, "symlink refusal not found"
p.write_text(t.replace(old, 'if false; then', 1))
UNREFUSE
expect_red "TEST-005" "tools/checks/skill.sh" "RULE-TEST-005"

# --- RULE-DOC-001 — the contract claims something untrue --------------------
printf '\nThe entry point is `tools/checks/does-not-exist.sh`.\n' >>"$SANDBOX/AGENTS.md"
expect_red "DOC-001" "tools/checks/contract.sh" "RULE-DOC-001"

# The counted claim itself: the MCP count, one higher than it is. Since ADR 0037 that count
# is compared against ops/surfaces/mcp-tools.json, not the index; the arm above proves a
# path claim can fail, this one that the count comparison can.
python3 - "$SANDBOX/AGENTS.md" <<'MCPCOUNT'
import pathlib
import re
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
m = re.search(r"MCP tools \((\d+)\)", t)
assert m, "MCP count not found"
p.write_text(t[: m.start(1)] + str(int(m.group(1)) + 1) + t[m.end(1) :])
MCPCOUNT
expect_red "DOC-001-count" "tools/checks/contract.sh" "RULE-DOC-001"

# --- RULE-DOC-002 — the contract outgrows its budget ------------------------
i=0
while [ "$i" -lt 260 ]; do printf 'padding line %s\n' "$i" >>"$SANDBOX/AGENTS.md"; i=$((i + 1)); done
expect_red "DOC-002" "tools/checks/contract.sh" "RULE-DOC-002"

# --- RULE-DOC-003 — a scoped contract defines a rule of its own -------------
printf '\nRULE-BE-999: the backend may do whatever it likes.\n' >>"$SANDBOX/backend/AGENTS.md"
expect_red "DOC-003" "tools/checks/contract.sh" "RULE-DOC-003"

# --- RULE-DOC-004 — a decision record cites an identifier nobody declared ---
# The drift that shipped in ADR 0015 and passed every gate: a record pointing at a risk id
# that the ledger does not declare. The reader chases a phantom, or concludes the risk is
# untracked. Reproduced here against a record the fixture creates, so the assertion does
# not depend on the content of any real ADR.
mkdir -p "$SANDBOX/docs/adr"
cat >"$SANDBOX/docs/adr/9999-fixture-dangling-reference.md" <<'ADR'
# ADR 9999 — a fixture record with a dangling reference

- **Status:** Accepted

Recorded as `RISK-FIXTURE-999`, which is declared nowhere.
ADR
expect_red "DOC-004" "tools/checks/contract.sh" "RULE-DOC-004"

# --- RULE-DOC-005 — a rule points at a heading that no longer exists ---------
#
# The realistic way this breaks is a rename, not a deletion: the section is still there,
# under a different title, so the document looks fine and only the pointer is dead. The
# fixture renames the heading RULE-HYG-001 and RULE-HYG-002 both point at.
python3 - "$SANDBOX/docs/task-interface.md" <<'PATCH'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "## Repository hygiene\n"
assert old in t, "the hygiene heading is not where the fixture expects it"
p.write_text(t.replace(old, "## Keeping the repository clean\n", 1))
PATCH
expect_red "DOC-005" "tools/checks/contract.sh" "RULE-DOC-005"

# --- RULE-RULE-001 — an executable rule with no fixture ---------------------
python3 - "$SANDBOX/rules/ledger.yaml" <<'PATCH'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "    fixture: tools/fixtures/negative.sh\n"
assert old in t, "fixture target not found in ledger.yaml"
p.write_text(t.replace(old, "", 1))
PATCH
expect_red "RULE-001" "tools/checks/contract.sh" "RULE-RULE-001"

# --- RULE-RULE-002 — an expired waiver --------------------------------------
#
# The whole point of an expiry: when the date passes, the gate stops. A waiver without a
# working expiry is a permanent exception wearing a temporary label.
#
# Whichever active waiver comes first, not a named one: resolved entries carry no `expires`,
# so the first date in the file is a live waiver's. Anchoring on one waiver's date broke this
# arm the day that waiver was resolved (brief 0056).
python3 - "$SANDBOX/rules/waivers.yaml" <<'PATCH'
import pathlib
import re
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
pattern = re.compile(r"^(\s+expires: )\d{4}-\d{2}-\d{2}$", re.M)
assert pattern.search(t), "no active waiver with an expiry in waivers.yaml"
p.write_text(pattern.sub(r"\g<1>2020-01-01", t, count=1))
PATCH
expect_red "RULE-002" "tools/checks/contract.sh" "RULE-RULE-002"

# --- RULE-RULE-003 — a suppression nobody approved --------------------------
printf '\nUNREVIEWED = 1  # noqa: S105\n' >>"$SANDBOX/backend/app/auth.py"
expect_red "RULE-003" "tools/checks/contract.sh" "RULE-RULE-003"

# --- RULE-TI-003 — a check pollutes stdout in JSON mode ---------------------
#
# This is the real bug this rule was written for: a check that prints a friendly summary
# without honouring JSON mode corrupts the stream for every machine consumer, while the
# human output still looks perfect.
cat >"$SANDBOX/tools/checks/chatty-fixture.sh" <<'CHATTY'
#!/bin/sh
set -eu
. "$(dirname -- "$0")/../lib.sh"
printf 'this line ignores JSON mode and breaks the stream\n'
exit 0
CHATTY
chmod +x "$SANDBOX/tools/checks/chatty-fixture.sh"
printf 'chatty-fixture       check           Prints to stdout regardless of JSON mode\n' \
	>>"$SANDBOX/tools/checks/profiles.conf"
expect_red "TI-003" "tools/checks/json-output.sh" "RULE-TI-003"

# --- RULE-OPS-001 — the one subprocess call loses its timeout ---------------
# The real failure mode, and the reason the rule exists: `timeout=10` is one keyword argument
# that nothing but this check is holding in place. Delete it and require the gate to say so.
python3 - "$SANDBOX/backend/app/services/task_runner.py" <<'DROPTIMEOUT'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = "        timeout=10,\n"
assert old in t, "the task_runner timeout is not where the fixture expects it"
p.write_text(t.replace(old, "", 1))
DROPTIMEOUT
expect_red "OPS-001" "tools/checks/timeouts.sh" "RULE-OPS-001"

# --- RULE-OPS-001 — an egress call arrives with no timeout ------------------
# The application makes no network calls today, so the egress half of this rule would
# otherwise be entirely unproven — a check that has only ever been observed on subprocess.
# Introduce the first HTTP client the way someone actually would, and require the gate to
# catch it before it reaches a worker.
python3 - "$SANDBOX/backend/app/services/task_service.py" <<'ADDEGRESS'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
p.write_text(
    "import httpx\n"
    + t
    + '\n\ndef _notify(url: str) -> None:\n    httpx.post(url, json={"ok": True})\n'
)
ADDEGRESS
expect_red "OPS-001-egress" "tools/checks/timeouts.sh" "RULE-OPS-001"

# --- RULE-OPS-002 — the resolved JWT secret is written to a logger ----------
# Startup is where a boot-time diagnostic lands, and startup_checks already holds the resolved
# secret in a local. One `%s` and every restart writes the signing key to the container log.
# The runtime redaction filter would catch this one on the way out — that is the point of
# having both — but the gate must refuse it at the call site, before it is ever emitted.
python3 - "$SANDBOX/backend/app/startup_checks.py" <<'LOGSECRET'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = '    secret = (settings.jwt_secret or "").strip()\n'
assert old in t, "the resolved secret is not where the fixture expects it"
t = t.replace("from app.config import settings", "import logging\n\nfrom app.config import settings", 1)
t = t.replace(old, old + '    logging.getLogger(__name__).info("jwt secret is %s", secret)\n', 1)
p.write_text(t)
LOGSECRET
expect_red "OPS-002-secret" "tools/checks/log-secrets.sh" "RULE-OPS-002"

# --- RULE-OPS-002 — a password and an API key go into an f-string -----------
# The second arm, and the likelier one: request-scoped logging added to the handlers that
# hold the credential. Both lines are written the way such a line is actually first written —
# an f-string, everything in scope interpolated because it was all right there. The import is
# aliased and the logger renamed, because a rule a rename defeats is advice.
python3 - "$SANDBOX/backend/app/routers/auth.py" <<'LOGCREDS'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
# The success path closes the login budget's reservation (brief 0069); the line after it is
# still inside the handler, with the password in scope.
login = "        attempt.succeed()\n"
# Anchored on the return alone: the handler now carries a legitimate log line of its own,
# and an anchor that spans it would break every time that line is reworded.
rotate = "    return ApiKeyInfo(api_key=new_key)\n"
assert login in t, "the login success path is not where the fixture expects it"
assert rotate in t, "regenerate_apikey is not where the fixture expects it"
t = "import logging as lg\n\n" + t
t = t.replace(
    login,
    login + '        lg.getLogger("audit").info(f"login ok: {body.username} / {body.password}")\n',
    1,
)
t = t.replace(
    rotate,
    '    _audit = lg.getLogger("audit")\n'
    + '    _audit.info("rotated key for %s: %s", username, new_key)\n'
    + rotate,
    1,
)
p.write_text(t)
LOGCREDS
expect_red "OPS-002-fstring" "tools/checks/log-secrets.sh" "RULE-OPS-002"

# --- RULE-OPS-002 — the new API key and its hash are logged ------------------
# Brief 0070 introduced two new credential parts: the minted key, which the creation route holds
# exactly once, and the SHA-256 the authentication path compares. Both arms log them the way a
# debugging line would first be written — and both must turn the gate red at the call site.
python3 - "$SANDBOX/backend/app/routers/auth.py" <<'LOGNEWKEY'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = '    issued, row = made\n'
assert old in t, "create_apikey is not where the fixture expects it"
t = t.replace(old, old + '    logger.info("minted %s", issued.api_key)\n', 1)
p.write_text(t)
LOGNEWKEY
expect_red "OPS-002-apikey" "tools/checks/log-secrets.sh" "RULE-OPS-002"

python3 - "$SANDBOX/backend/app/database.py" <<'LOGKEYHASH'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = '    secret_hash = api_key_hash(api_key)\n'
assert old in t, "authenticate_api_key is not where the fixture expects it"
t = t.replace(old, old + '    logger.debug("api key lookup", extra={"looked_up": secret_hash})\n', 1)
p.write_text(t)
LOGKEYHASH
expect_red "OPS-002-apikey-hash" "tools/checks/log-secrets.sh" "RULE-OPS-002"

# --- RULE-SEC-003 — a username is joined onto the data root again ------------
# SEC-001 exactly as it was written: `_run` building TASKDATA from the account name instead of
# taking the resolved store. The type annotation would still say TaskStore; only this rule and
# the storage tests stand between the regression and production.
python3 - "$SANDBOX/backend/app/services/task_runner.py" <<'USERNAMEPATH'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
old = '        "TASKDATA": str(store.path),\n'
assert old in t, "the TASKDATA line is not where the fixture expects it"
t = t.replace("from app.task_storage import TaskStore\n", "from app.config import settings\nfrom app.task_storage import TaskStore\n", 1)
t = t.replace(old, '        "TASKDATA": str(settings.data_root / store.account),\n', 1)
p.write_text(t)
USERNAMEPATH
expect_red "SEC-003" "tools/checks/storage-binding.sh" "RULE-SEC-003"

# --- RULE-OPS-003 — the deploy compose asks the host for privilege ----------
# Since the forced command applies this file at the deployed commit, an edit here reaches the
# host directly. `privileged: true` is the shortest path from "merged a YAML change" to "owns
# the machine", and it is one line in a file that reviews mostly skim.
python3 - "$SANDBOX/ops/deploy/docker-compose.yml" <<'PRIVESC'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "    restart: unless-stopped\n"
assert anchor in t, "the compose file does not look as the fixture expects"
p.write_text(t.replace(anchor, anchor + "    privileged: true\n", 1))
PRIVESC
expect_red "OPS-003-privileged" "tools/checks/deploy-compose.sh" "RULE-OPS-003"

# --- RULE-OPS-003 — the deploy compose mounts the host in ------------------
# The quieter half, and the more likely one: a bind mount whose source climbs out of the
# service directory. Mounting the docker socket is the canonical way a container stops being
# one, and it looks like ordinary plumbing in a diff.
python3 - "$SANDBOX/ops/deploy/docker-compose.yml" <<'HOSTMOUNT'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "      - ./data:/app/data\n"
assert anchor in t, "the data mount is not where the fixture expects it"
p.write_text(t.replace(anchor, anchor + "      - /var/run/docker.sock:/var/run/docker.sock\n", 1))
HOSTMOUNT
expect_red "OPS-003-hostmount" "tools/checks/deploy-compose.sh" "RULE-OPS-003"

# --- RULE-OPS-004 — a service gets its writable root back ------------------------
# One line in a long YAML block, and the backend's whole filesystem — its code included — is
# writable again to whatever runs in it (finding SEC-003, ADR 0048).
python3 - "$SANDBOX/ops/deploy/docker-compose.yml" <<'WRITABLEROOT'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = '    user: "${RUNWAY_BACKEND_USER:-0:0}"\n'
assert anchor in t and "    read_only: true\n" in t, "the backend's hardening is not where the fixture expects it"
p.write_text(t.replace("    read_only: true\n", "", 1))
WRITABLEROOT
expect_red "OPS-004-writable" "tools/checks/deploy-compose.sh" "RULE-OPS-004"

# --- RULE-OPS-004 — the compose overrides the image back to root ------------------
# The quiet way to undo a USER line: the compose `user:` wins over the image, and "0:0" is a
# perfectly well-formed value.
python3 - "$SANDBOX/ops/deploy/docker-compose.yml" <<'ROOTUSER'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "    image: ghcr.io/ulrichschinz/runway-frontend:${RUNWAY_SHA:-latest}\n"
assert anchor in t, "the frontend's image line is not where the fixture expects it"
p.write_text(t.replace(anchor, anchor + '    user: "0:0"\n', 1))
ROOTUSER
expect_red "OPS-004-root-user" "tools/checks/deploy-compose.sh" "RULE-OPS-004"

# --- RULE-OPS-004 — root spelled with a leading zero -------------------------------
# Docker parses "00" as uid 0. A check comparing strings to "0" would take `00:00` in both the
# compose and the Dockerfile for a matching non-root pair, and the container would run as root
# behind a green gate.
python3 - "$SANDBOX/ops/deploy/docker-compose.yml" "$SANDBOX/frontend/Dockerfile" <<'ZEROPAD'
import pathlib
import sys

compose, dockerfile = (pathlib.Path(a) for a in sys.argv[1:3])
t = compose.read_text()
anchor = "    image: ghcr.io/ulrichschinz/runway-frontend:${RUNWAY_SHA:-latest}\n"
assert anchor in t, "the frontend's image line is not where the fixture expects it"
compose.write_text(t.replace(anchor, anchor + '    user: "00:00"\n', 1))
t = dockerfile.read_text()
anchor = "USER 10002:10002\n"
assert anchor in t, "frontend/Dockerfile has no USER line where the fixture expects it"
dockerfile.write_text(t.replace(anchor, "USER 00:00\n", 1))
ZEROPAD
expect_red "OPS-004-zero-pad" "tools/checks/deploy-compose.sh" "RULE-OPS-004"

# --- RULE-OPS-004 — the image loses its USER --------------------------------------
# Without a USER in the final stage, any service whose compose line is later dropped runs as
# root, and the image no longer says which uid owns what it writes.
python3 - "$SANDBOX/frontend/Dockerfile" <<'NOUSER'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "USER 10002:10002\n"
assert anchor in t, "frontend/Dockerfile has no USER line where the fixture expects it"
p.write_text(t.replace(anchor, "", 1))
NOUSER
expect_red "OPS-004-no-user" "tools/checks/deploy-compose.sh" "RULE-OPS-004"

# --- RULE-OPS-004 — the backend image switches before its data has -----------------
# While SHIM-OPS-001 stands, the backend image must default to the compose fallback's uid 0.
# An image defaulting to 10001 works under the new compose and fails every write under the
# previous one, which the host keeps whenever its deploy script does not extract the new file
# (RISK-OPS-002) — behind a green /api/health.
python3 - "$SANDBOX/backend/Dockerfile" <<'EARLYUSER'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "USER 0:0\n"
assert anchor in t, "backend/Dockerfile has no transitional USER line where the fixture expects it"
p.write_text(t.replace(anchor, "USER 10001:10001\n", 1))
EARLYUSER
expect_red "OPS-004-early-user" "tools/checks/deploy-compose.sh" "RULE-OPS-004"

# --- RULE-OPS-004 — the shim is removed and the root backend stays -----------------
# The exception is only an exception while SHIM-OPS-001 is declared. Removing the shim and
# forgetting the compose is the contract step done halfway, and must go red.
python3 - "$SANDBOX/rules/shims.yaml" <<'NOSHIMOPS'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
start = t.index("  - id: SHIM-OPS-001\n")
end = t.find("\n  - id: ", start + 1)
p.write_text(t[:start] + (t[end + 1 :] if end >= 0 else ""))
NOSHIMOPS
expect_red "OPS-004-shim-gone" "tools/checks/deploy-compose.sh" "RULE-OPS-004"

# --- RULE-OPS-004 — a later security_opt entry turns no-new-privileges back off ----
# Docker applies security_opt in order and the last no-new-privileges value wins. A check that
# only asks whether `no-new-privileges:true` appears somewhere takes this for hardened.
python3 - "$SANDBOX/ops/deploy/docker-compose.yml" <<'NNPOVERRIDE'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "      - no-new-privileges:true\n"
assert anchor in t, "no-new-privileges is not where the fixture expects it"
p.write_text(t.replace(anchor, anchor + "      - no-new-privileges:false\n", 1))
NNPOVERRIDE
expect_red "OPS-004-nnp-override" "tools/checks/deploy-compose.sh" "RULE-OPS-004"

# --- RULE-OPS-004 — the seccomp profile is switched off ----------------------------
# One more list entry beside a correct one. Unconfined seccomp (or apparmor, or label=disable)
# hands the container every syscall the default profile withholds.
python3 - "$SANDBOX/ops/deploy/docker-compose.yml" <<'SECCOMP'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "      - no-new-privileges:true\n"
assert anchor in t, "no-new-privileges is not where the fixture expects it"
p.write_text(t.replace(anchor, anchor + "      - seccomp:unconfined\n", 1))
SECCOMP
expect_red "OPS-004-seccomp" "tools/checks/deploy-compose.sh" "RULE-OPS-004"

# --- RULE-OPS-004 — root comes back as a supplementary group -----------------------
# `user:` is non-root in both halves, and `group_add: ["0"]` gives the process gid 0 anyway:
# every root-group-writable file in the image and on the mounts is its to write.
python3 - "$SANDBOX/ops/deploy/docker-compose.yml" <<'GROUPROOT'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "    image: ghcr.io/ulrichschinz/runway-frontend:${RUNWAY_SHA:-latest}\n"
assert anchor in t, "the frontend's image line is not where the fixture expects it"
p.write_text(t.replace(anchor, anchor + '    group_add: ["0"]\n', 1))
GROUPROOT
expect_red "OPS-004-group-root" "tools/checks/deploy-compose.sh" "RULE-OPS-004"

# --- RULE-OPS-003 — a service joins the host's process namespace -------------------
# `pid: host` lets the container see and signal every process on the machine; `ipc`, `uts`,
# `userns_mode` and `cgroup` set to host undo their namespace the same way.
python3 - "$SANDBOX/ops/deploy/docker-compose.yml" <<'HOSTPID'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "    image: ghcr.io/ulrichschinz/runway-frontend:${RUNWAY_SHA:-latest}\n"
assert anchor in t, "the frontend's image line is not where the fixture expects it"
p.write_text(t.replace(anchor, anchor + "    pid: host\n", 1))
HOSTPID
expect_red "OPS-003-host-pid" "tools/checks/deploy-compose.sh" "RULE-OPS-003"

# --- RULE-OPS-003 — a host device is passed in --------------------------------------
# A block device in the container is the host's disk, readable and writable below every
# filesystem permission.
python3 - "$SANDBOX/ops/deploy/docker-compose.yml" <<'DEVICES'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "    image: ghcr.io/ulrichschinz/runway-frontend:${RUNWAY_SHA:-latest}\n"
assert anchor in t, "the frontend's image line is not where the fixture expects it"
p.write_text(t.replace(anchor, anchor + '    devices: ["/dev/sda:/dev/sda"]\n', 1))
DEVICES
expect_red "OPS-003-devices" "tools/checks/deploy-compose.sh" "RULE-OPS-003"

# --- RULE-OPS-004 — the frontend compose is switched before its image is the rollback target --
# While SHIM-OPS-002 stands the frontend block must still start the previous deploy's image,
# root nginx writing /etc/nginx. `read_only: true` here looks like more hardening and turns the
# deploy into one that pinning RUNWAY_SHA cannot roll back.
python3 - "$SANDBOX/ops/deploy/docker-compose.yml" <<'EARLYFRONT'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "    image: ghcr.io/ulrichschinz/runway-frontend:${RUNWAY_SHA:-latest}\n"
assert anchor in t, "the frontend's image line is not where the fixture expects it"
p.write_text(t.replace(anchor, anchor + "    read_only: true\n", 1))
EARLYFRONT
expect_red "OPS-004-early-front" "tools/checks/deploy-compose.sh" "RULE-OPS-004"

# --- RULE-OPS-004 — SHIM-OPS-002 is removed and the frontend block stays transitional --
# The frontend switch done halfway: the exception goes, the compose does not change, and the
# frontend would keep a writable root and every default capability behind a green gate.
python3 - "$SANDBOX/rules/shims.yaml" <<'NOSHIMFRONT'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
start = t.index("  - id: SHIM-OPS-002\n")
end = t.find("\n  - id: ", start + 1)
p.write_text(t[:start] + (t[end + 1 :] if end >= 0 else ""))
NOSHIMFRONT
expect_red "OPS-004-front-shim-gone" "tools/checks/deploy-compose.sh" "RULE-OPS-004"

# --- RULE-OPS-005 — a header loses `always` ---------------------------------------
# It still appears on every 200, so nothing looks wrong in a browser; it is gone from every
# 404 and 502, which are the responses an attacker can provoke (finding SEC-004).
python3 - "$SANDBOX/frontend/nginx.conf" <<'NOALWAYS'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = 'add_header X-Content-Type-Options "nosniff" always;'
assert anchor in t, "the nosniff header is not where the fixture expects it"
p.write_text(t.replace(anchor, 'add_header X-Content-Type-Options "nosniff";', 1))
NOALWAYS
expect_red "OPS-005-no-always" "tools/checks/edge-headers.sh" "RULE-OPS-005"

# --- RULE-OPS-005 — a location declares a header of its own ------------------------
# The likeliest regression: a caching header for the SPA. nginx then inherits none of the
# server's add_header lines into that location, and every security header vanishes from it.
python3 - "$SANDBOX/frontend/nginx.conf" <<'LOCATIONHEADER'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "    location / {\n"
assert anchor in t, "the SPA location is not where the fixture expects it"
p.write_text(t.replace(anchor, anchor + '        add_header Cache-Control "no-cache";\n', 1))
LOCATIONHEADER
expect_red "OPS-005-location" "tools/checks/edge-headers.sh" "RULE-OPS-005"

# --- RULE-OPS-005 — the strict policy allows inline script --------------------------
# 'unsafe-inline' in script-src is the one word that turns a CSP back into decoration.
python3 - "$SANDBOX/frontend/nginx.conf" <<'UNSAFEINLINE'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "default-src 'self'; script-src 'self';"
assert anchor in t, "the strict policy is not where the fixture expects it"
p.write_text(t.replace(anchor, "default-src 'self'; script-src 'self' 'unsafe-inline';", 1))
UNSAFEINLINE
expect_red "OPS-005-unsafe" "tools/checks/edge-headers.sh" "RULE-OPS-005"

# --- RULE-OPS-005 — HSTS from the inner HTTP server ---------------------------------
# It looks like hardening and is a claim about hosts this server cannot see.
python3 - "$SANDBOX/frontend/nginx.conf" <<'HSTS'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
anchor = "    server_tokens off;\n"
assert anchor in t, "server_tokens is not where the fixture expects it"
hsts = '    add_header Strict-Transport-Security "max-age=63072000" always;\n'
p.write_text(t.replace(anchor, anchor + hsts, 1))
HSTS
expect_red "OPS-005-hsts" "tools/checks/edge-headers.sh" "RULE-OPS-005"

# --- RULE-OPS-005 — the enforced policy falls back to the subset -----------------------------
# Since brief 0080 the strict policy is the enforced one and SHIM-WEB-001 is gone. Putting back
# the pre-0080 enforced header (framing, plugins, base URI, form targets only) must be red: with
# no shim, the gate requires the strict policy enforced.
python3 - "$SANDBOX/frontend/nginx.conf" <<'WEAKCSP'
import pathlib
import re
import sys

p = pathlib.Path(sys.argv[1])
t = p.read_text()
weak = "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"
t2, n = re.subn(r'(add_header Content-Security-Policy ")[^"]*(")', r"\g<1>" + weak + r"\g<2>", t, count=1)
assert n == 1, "the enforced Content-Security-Policy header is not where the fixture expects it"
p.write_text(t2)
WEAKCSP
expect_red "OPS-005-weak-enforced" "tools/checks/edge-headers.sh" "RULE-OPS-005"

# --- RULE-GOV-002 — the decay review silently stopped happening -------------
#
# The failure this rule exists for is not a bad review; it is no review. A scheduled
# workflow that stops producing evidence — a runner change, an expired token, a branch
# rename — leaves every other check green, and the only thing that ever notices is a date.
#
# So the fixture produces a REAL review in the sandbox first, then backdates it past its
# own overdue limit and recomputes the hash by the documented recipe. That matters twice
# over: a report with a stale date and a stale hash would go red for the wrong reason and
# the fixture would pass vacuously, and recomputing the hash here rather than calling the
# tool is an independent check that the recipe in docs/task-interface.md is the one the
# gate actually uses.
(cd "$SANDBOX" && python3 tools/index/build.py >/dev/null 2>&1) || true
(cd "$SANDBOX" && backend/.venv/bin/python tools/decay_review.py >/dev/null 2>&1) || true
python3 - "$SANDBOX/ops/decay-review.json" "$(cd "$SANDBOX" && git rev-parse HEAD)" <<'DECAYSTALE'
import datetime
import hashlib
import json
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
record = json.loads(p.read_text())
# Without this the fixture could pass vacuously on the PARENT repository's report, whose
# revision the sandbox has never heard of — red, but for the wrong reason.
assert record["repo_revision"] == sys.argv[2], "the review did not run in the sandbox"
overdue = int(record["overdue_after_days"])
record["generated_at"] = (
    datetime.date.today() - datetime.timedelta(days=overdue + 30)
).isoformat()
body = {k: v for k, v in record.items() if k != "report_sha256"}
record["report_sha256"] = hashlib.sha256(
    json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()
p.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
DECAYSTALE
expect_red "GOV-002-overdue" "tools/checks/decay-freshness.sh" "RULE-GOV-002"
# The review rebuilt the sandbox index around an evidence file that reset() has just
# removed again, so the index is now stale for whatever runs next.
(cd "$SANDBOX" && python3 tools/index/build.py >/dev/null 2>&1) || true

# --- RULE-GATE-001 — the profile blows its runtime budget -------------------
#
# A budget of 0 alone proves nothing: the suite finishes inside a second and 0 > 0 is
# false. The breach must be real, so run a profile containing only a check that is
# genuinely too slow.
cat >"$SANDBOX/tools/checks/slow-fixture.sh" <<'SLOW'
#!/bin/sh
set -eu
. "$(dirname -- "$0")/../lib.sh"
sleep 3
ok "deliberately slow"
SLOW
chmod +x "$SANDBOX/tools/checks/slow-fixture.sh"
printf '# fixture\nslow-fixture         check           Deliberately exceeds the budget\n' \
	>"$SANDBOX/tools/checks/profiles.conf"
printf 'check=1\nverify=600\n' >"$SANDBOX/tools/checks/budgets.conf"
set +e
out=$(cd "$SANDBOX" && ./run check 2>&1)
rc=$?
set -e
if [ "$rc" -eq "$EX_RULE" ] && printf '%s' "$out" | grep -q 'RULE-GATE-001'; then
	printf '  PASS  %-18s %s went red\n' "GATE-001" "RULE-GATE-001"
	pass=$((pass + 1))
	record_rule RULE-GATE-001
else
	printf '  FAIL  %-18s expected exit %s naming RULE-GATE-001, got exit %s\n' \
		"GATE-001" "$EX_RULE" "$rc" >&2
	printf '%s\n' "$out" | sed 's/^/          /' >&2
	fail=$((fail + 1))
fi
reset

# --- coverage -----------------------------------------------------------------
#
# An arm count is not a rule count. Until Step 16d this script printed the number of arms
# that passed and every document downstream read it as the number of rules proven — which
# was three higher than the truth, and had already been used to argue against adding an
# arm. So the accounting is done here instead of inferred: the ledger says which rules
# declare tools/fixtures/negative.sh as their fixture, and every one of them must have
# been observed going red above. A rule that quietly stops being exercised is exactly the
# untested shell call RULE-GATE-002 exists to prevent.

sort -u "$COVERED" >"$COVERED.uniq" && mv "$COVERED.uniq" "$COVERED"
printf '  %s fixture arm(s) passed, %s failed\n' "$pass" "$fail"

python3 - "$LEDGER" "$COVERED" <<'COVERAGE' || fail=$((fail + 1))
import re
import sys

ledger, covered_path = sys.argv[1], sys.argv[2]

automated: list[str] = []
declared: list[str] = []
rid = None
pending = False
for line in open(ledger, encoding="utf-8"):
    if line.startswith("residual_risks:"):
        break
    match = re.match(r"  - id: (\S+)", line)
    if match:
        rid, pending = match.group(1), False
        continue
    if pending:
        if line.strip():
            (automated if line.split()[0] == "tools/fixtures/negative.sh" else declared).append(rid)
            pending = False
        continue
    match = re.match(r"    fixture: ?(.*)$", line)
    if match and rid:
        value = match.group(1).strip()
        if value in (">", "|", ">-", "|-"):
            pending = True
        else:
            (automated if value.split()[0] == "tools/fixtures/negative.sh" else declared).append(rid)

covered = {line.strip() for line in open(covered_path, encoding="utf-8") if line.strip()}
missing = sorted(set(automated) - covered)
total = len(automated) + len(declared)

print(
    f"  {len(covered)} of {total} executable rules proven able to fail; "
    f"{len(declared)} declare no automated fixture ({', '.join(sorted(declared))})"
)
for rule in missing:
    print(f"  FAIL  {rule} declares an automated fixture that no arm exercised", file=sys.stderr)
sys.exit(1 if missing else 0)
COVERAGE

[ "$fail" -eq 0 ] || exit "$EX_RULE"

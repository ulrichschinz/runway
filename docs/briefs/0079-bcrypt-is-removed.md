# Change Impact Brief 0079 — bcrypt is removed: the contract step of brief 0067

| Field | Value |
|---|---|
| **Requested outcome** | Uli, 2026-12-17: carry out the contract step of [brief 0067](0067-passwords-are-hashed-with-argon2id.md) now — "remove bcrypt verification, the dummy, the soak writer, `password_kdf_expand_at` and the `bcrypt` dependency" (its Deferred table) — and retire `SHIM-SEC-009`. |
| **Owning unit** | `be/leaves` — `backend/app/auth.py` (bcrypt, the phase machinery, the dummy, `measure()`), `backend/app/models.py` (`Token.password_change_required` deprecated; the soak sentence leaves the password description), `backend/app/logging_setup.py` (comment only). `be/adapters/db` — `backend/app/database.py` (`KDF_EXPAND_KEY`, `get_password_kdf_expand_at`, the boot-time row write), `backend/app/audit.py` (comment only). `be/routers` — `backend/app/routers/auth.py` (login, register, password change). `be/services` — `backend/app/services/password_reset.py`. `fe/shared` — `passwordPolicy.js`, `settingsRules.js`, both message catalogues. `fe/identity` — `LoginPage.vue` (comment); the old UI's `LoginView.vue`, `SettingsView.vue` (comments). `ops` — `backend/requirements.txt`, both locks, `ops/surfaces/openapi.json`, `rules/shims.yaml`, `rules/ledger.yaml`. `docs` — this brief, ADR 0044, `docs/operations.md`, `docs/security.md`, `docs/threat-model.md`, `README.md`, `backend/AGENTS.md`. `tests`. |
| **Applicable contracts** | [`AGENTS.md`](../../AGENTS.md) §5 (REST through the migration pattern — this is its *contract* step; SQLite schema forward-only; locks regenerated, never hand-edited), §6 (`rules/ledger.yaml` needs owner approval, `RISK-GOV-001`); [`backend/AGENTS.md`](../../backend/AGENTS.md); [`frontend/AGENTS.md`](../../frontend/AGENTS.md) (pure rules in `fe/shared`, tested). No gate rule is added or changed, so the META-RULE is not engaged. |
| **Governed by** | **Amended:** [ADR 0044](../adr/0044-credential-lifecycle-jwt-password-and-api-key.md) Decision 5 (a dated "Contract — done" section). Respected: [ADR 0047](../adr/0047-audit-retention-and-versioned-migrations.md) (no schema step: no schema changes), [ADR 0021](../adr/0021-supply-chain-pinning.md) / [ADR 0034](../adr/0034-the-lock-must-match-the-intent.md) (the lock workflow). |
| **Rule IDs introduced** | None. **Retired:** shim `SHIM-SEC-009` (removed from `rules/shims.yaml`). Ledger: `RISK-DEP-003` narrowed (bcrypt gone; its re-open trigger named this step), `RISK-TEST-003` reworded (no bcrypt dummy). |
| **Entry points** | `POST /auth/login`, `POST /auth/register`, `PUT /auth/password`; `python -m app.services.password_reset`; `python -m app.auth`; the boot path `init_db()` (no longer writes the timeline row). |
| **Affected public surfaces** | **REST/OpenAPI — changed, descriptions only, nothing removed:** `Token.password_change_required` stays (boolean, default false), now **always false** and marked `deprecated: true`; the two new-password fields lose the sentence about the 7-day 72-byte limit. A password of 72 bytes or more is accepted in every phase (the soak's 422 is gone — it could no longer fire in production, past Switch 1). **MCP — unchanged** (27; auth routes are REST-only). **DB schema — unchanged** (`ops/surfaces/db-schema.sql` did not move; a `site_settings` row is data, not schema). **Env vars, SPA routes, `localStorage` keys — unchanged.** |
| **Known dependents** | From `./run impact` (index `current`, revision `bf3ae85c56a2`, 2115 nodes / 3528 edges): `auth.py` → `dependencies.py`, `main.py`, `models.py`, `routers/auth.py`, `services/password_reset.py`, and transitively every router; `database.py` → `audit.py`, `dependencies.py`, `main.py`, the routers, `services/password_reset.py`; `passwordPolicy.js` → `LoginPage.vue`, `settingsRules.js`, `LoginView.vue`, `SettingsView.vue`. Protecting tests: `test_password_kdf.py`, `test_login_budget.py`, `test_logging.py`, `test_audit.py`, `test_session_revocation.py`; `passwordPolicy.test.js`, `settingsRules.test.js`, `useAccount.test.js`. |
| **Uncertain / dynamic areas** | `BLIND-TEST-001` (routers through the TestClient only). Production state is not visible from the repository: the evidence below is the operator's query on 2026-12-17. A bcrypt hash written into `users` *after* that query (an old backup restored in place) would lock that account out — by design, recoverable by the operator reset. |
| **Analogous implementations** | Brief 0067's own deferred table (the step list this change carries out). `SHIM-SEC-008`'s `auth_version_expand_at` row (still in use; not touched). |
| **Delivery Pattern** | **Public-Surface or Data Migration — the contract step** (expand → migrate → switch → **contract**) **and Security or Operability Change** (failure scenario, control, red test first). |
| **Required tests** | Unit/ASGI: a `$2…` hash — passlib's own vectors, with the **right** password — is refused (401, same text, no rehash, audited as an ordinary failure) and is no current password for a change; exactly one Argon2id verification per login for an unknown account, a bcrypt-stored account (wrong and right password), a garbage hash and an Argon2id account; rehash-on-login of an Argon2id hash at old parameters (once, audited, no session ends, compare-and-swap under a racing change); the retired row is not written on a fresh database and an existing one survives a boot untouched; the operator reset recovers a bcrypt account and stores a long password whole; `measure()` reports one budget; `bcrypt` is in neither the intent nor a lock; the bcrypt machinery names are gone. Frontend pure logic: `set.pw.same` only for an identical password. Container: not applicable — no Taskwarrior path changes; the existing suite runs. |
| **Intended scope** | As listed. **Not** in scope: removing `password_change_required` from the schema (a public-surface contract of its own, see Decisions); the frontend's now-dead branch for it (`landingAfterLogin`, the `set.pw.required` banner — they stay correct while the field exists); the `bcrypt` redaction pattern in `logging_setup.py` (kept); any production action. |
| **Base revision** | `bf3ae85` (`main`, PR #115 merged), branch `security/remove-bcrypt` |

## Evidence: no bcrypt hash is left (2026-12-17)

`SHIM-SEC-009`'s `evidence` field asked for `SELECT COUNT(*) FROM users WHERE hashed_password LIKE '$2%'`
to be zero on the deploy host. Queried by the operator on 2026-12-17:

```
SELECT substr(hashed_password, 1, 4), COUNT(*) FROM users GROUP BY 1;
$arg|2
```

Two accounts, both Argon2id; zero `$2…` hashes. The last bcrypt account with an owner was rehashed by the
login path when its owner logged in on 2026-12-17. The only other bcrypt account, the inactive test
account `rwa-test`, was deleted by the operator on 2026-12-17 at the owner's request, after a backup to
`/root/backups/runway/2026-12-17-delete-rwa-test/`.

`site_settings.password_kdf_expand_at` in production is 2026-11-26 07:50:27 UTC: Switch 1 (day 7,
2026-12-03) has passed; **Switch 2 (day 67, 2027-02-01) has not.**

## Decisions

1. **Contract before Switch 2 — the owner's decision.** `SHIM-SEC-009`'s `removal` field and brief 0067's
   deferred table asked for "no `$2…` hash left **and** day 67 passed". Uli decided on 2026-12-17 to
   contract now. Reasoning: the 67-day window exists only to give an account whose bcrypt hash matched a
   password of 72 bytes or more time to set a new one; with no bcrypt hash left, the window protects
   nobody, and keeping bcrypt until February keeps a dependency, a second KDF on every login (≈170 ms of
   the ≈250 ms a login cost) and a branch of auth code that can only ever run against a hash that is not
   there. Recorded in ADR 0044 Decision 5.
2. **`Token.password_change_required` stays, always false, deprecated.** It is a field of the public REST
   surface (`ops/surfaces/openapi.json`) and the README documents it; a client that reads it must not
   break. The OpenAPI document marks it `deprecated: true` and says why. Removing it is a public-surface
   contract of its own (announce, then delete), not part of this change. The SPA still honours it
   (`landingAfterLogin`); that branch is dead while the server says false and goes with the field.
3. **The `password_kdf_expand_at` row is left in place, not deleted.** Nothing writes or reads it any more.
   Deleting it at boot would be a data change with a rollback hazard: the image before this one, if
   rolled back to, writes the row anew when it is missing (`INSERT OR IGNORE` at "now") and thereby
   **restarts a 7-day soak in which new and changed passwords are written as bcrypt** — hashes this image
   would then refuse after a roll forward. Left alone, the row keeps that image past its soak, writing
   Argon2id. A one-row orphan in a key/value table costs nothing; no schema step is involved, so
   ADR 0047's versioned migrations are not engaged.
4. **A stored hash that is not Argon2id fails verification at the same cost.** `check_password` verifies
   exactly one Argon2id hash per call: the stored one when it starts `$argon2id$`, the dummy otherwise —
   unknown account, a leftover `$2…` hash, garbage. The uniform-work property of brief 0067 (Control 6)
   holds with one KDF instead of two. Such an account is recovered by the operator reset.
5. **`SHIM-SEC-009` is retired by deleting its entry.** `rules/shims.yaml` is the countdown of shapes
   still accepted; one that is no longer accepted has no entry. Its history stays in brief 0067, ADR 0044
   and this brief. No fixture referenced it (`RULE-SEC-002`'s negative arm backdates a different shim's
   date).
6. **What goes with bcrypt** (brief 0067 R2, R6): the soak's refusal of a new password of 72 bytes or more
   and the refusal of a new password sharing the current one's first 72 bytes existed only because bcrypt
   read 72 bytes. Both are removed, server and SPA; the SPA keeps refusing a new password *equal* to the
   current one (`set.pw.same`). The 4096-byte bound on a *given* password (R7) and the NUL rule (R3) stay:
   they are published and loosening them is not this change's business.

## Failure scenario

1. **A dead path that still runs.** Every login paid a cost-12 bcrypt check (≈170 ms on the development
   host, about 2/3 of a login) against a dummy, to hide a scheme no account uses any more; the global
   login brake (300 failures per window) was sized against that cost.
2. **A dependency kept for nothing.** `bcrypt` 4.0.1 stayed pinned (Dependabot #53 was closed unmerged in
   brief 0078 for this reason), carrying its own advisory surface and a Rust binding that panics on a
   truncated hash (guarded by a shape check that would also have to be maintained).
3. **A restored bcrypt hash after the contract** must not log in, must not 500 (the binding is gone), must
   not be faster or slower to refuse than an unknown account, and must not be rehashed from what was typed.

## Control

- `auth.py`: bcrypt, `legacy_bcrypt_hash`, `LEGACY_BCRYPT_COST`, `BCRYPT_INPUT_BYTES`, `_BCRYPT_SHAPE`,
  `_bcrypt_matches`, `_scheme`, `KDF_SOAK`, `LONG_BCRYPT_WINDOW`, `KdfPhase`, `kdf_phase`, `hash_for`,
  `new_password_problem`, `keeps_the_ambiguous_prefix`, `LOGIN_BUDGET_MS` and the `change_required` /
  `legacy_refused` outcomes are gone. `check_password(password, stored)` does one Argon2id verification
  (stored or dummy); `PasswordCheck` is `ok` and `rehash`. `measure()` times one verification and a whole
  failed login against one budget, 250 ms.
- `routers/auth.py`: no phase lookup; register and change hash with `hash_password`; the login's audit rows
  carry no bcrypt detail; the account lookup is a small `_account()` helper — the last await before the KDF,
  where `test_login_budget.py` holds a burst (it held `_phase` before).
- `database.py`: `KDF_EXPAND_KEY`, `get_password_kdf_expand_at` and the boot-time `INSERT OR IGNORE` are
  gone; a comment says why an existing row is left.
- `password_reset.py`: always Argon2id, no phase rule.
- `requirements.txt`: `bcrypt` and its comment removed; `make lock` removed exactly `bcrypt==4.0.1` from both
  locks and nothing else.

## Test evidence

All on 2026-12-17, arm64 Mac. The "before" column is the new test file run against the unchanged
production code at `bf3ae85` (in a detached worktree, same venv, bcrypt still installed).

| Tier | What | Before the control (`bf3ae85`) | After |
|---|---|---|---|
| ASGI/REST | `TestABcryptHashIsRefused::test_the_right_password_no_longer_logs_in` — passlib's six vectors with their real passwords; the cost-12 vector; the audit row | **red** on all eight: `assert (200, '{"access_token"…') == (401, …)`; no `auth.login.failed` row | `401 Invalid credentials`, hash unchanged, no `auth.password.rehashed` row, one ordinary failure row |
| ASGI/REST | `…::test_it_is_no_current_password_for_a_change` | **red** (`assert 200 == 400`) | `400`, hash unchanged |
| Unit, uniform work | `TestUniformWork` — Argon2id `verify` calls per failed login: unknown, bcrypt (wrong and right password), garbage hash, Argon2id; the same answer for all | **red** (`assert 200 == 401`: the bcrypt account's right password logged in) | `["argon2"]` for all five; one answer |
| Unit | `TestKdfUnit::test_the_bcrypt_machinery_is_gone`, `test_an_unrecognised_hash_never_verifies` (incl. the cost-12 vector and every passlib vector with its own password), `test_the_check` | **red** (the names exist; `check_password` required `phase`) | green |
| ASGI/REST | `TestTheSeventyTwoBytePair::test_a_new_long_password_may_share_the_old_ones_first_72_bytes` | green before too (R6 refused only an ambiguous current password) | green — pins that nothing of R6 is left server-side |
| Migration | `TestRehashOnLogin` — an Argon2id hash at t=2 is rehashed once at the current parameters, audited, `auth_version` unchanged, an old token survives; a current hash is not rehashed | green — the behaviour existed; only its bcrypt variant was tested | green |
| DB integration | `TestTheRetiredTimelineRow` — a fresh database has no `password_kdf_expand_at` row; an existing one survives `init_db()` with its value | **red** (the fresh boot wrote the row; the second test's own `INSERT` then collided with it — a setup error, not a behavioural red: the old image kept an existing row too) | green |
| DB / parallel | `TestRehashCompareAndSwap` — the rehash never overwrites a changed hash, also under a racing change | green (bcrypt account) | green (Argon2id account at old parameters) |
| Recovery | `TestTheOperatorResetEntryPoint` — recovers a bcrypt account (its password refused before the reset), ends its sessions, audited with actor `operator`; stores an 80-byte password whole; refusals change nothing | **red** for the bcrypt account (its password still logged in); the others green — the suite ran past the soak | green |
| Unit | `TestTheMeasurement` — one budget, no bcrypt line | **red** (`check_password` called with `phase`) | green |
| Dependency | `test_bcrypt_is_not_a_dependency_any_more` — not in `requirements.txt` or either lock | **red** | green |
| Logging | the bcrypt redaction case uses a bcrypt-*shaped* string built in the test (bcrypt can no longer produce one) | — | green; the pattern stays (`RISK-OPS-005`) |
| Frontend pure logic | `settingsRules.test.js` — `set.pw.same` only for an identical password; a shared 72-byte prefix passes | **red** (`expected 'set.pw.same' to be null`) | green |

Removed with the code they tested: `TestTheAmbiguousLegacyCase`, `TestTheSoak`, `TestNoAliasDuringTheSoak`,
`TestTheForcedChangeCannotKeepThePrefix`, `TestALegacyPasswordLongerThanTheNewMaximum` (its 4096-byte bound
test moved to `TestPasswordLimitsInBytes`), the passlib-vector *verification* tests and the phase boundaries.

## Results

- Backend unit tier **1867 passed**; coverage 96 % (floor 90 %). Frontend **893 passed**; lint clean.
- `./run surfaces`: **only `openapi.json` moved** — `password_change_required` gains `deprecated: true` and
  a new description, the two new-password descriptions lose the soak sentence. MCP tools, DB schema, SPA,
  env vars unchanged.
- `make lock`: `bcrypt==4.0.1` (and its hashes) removed from `requirements.lock` and
  `requirements-dev.lock`; nothing else moved.
- `make check` on `2c1d080`: **GREEN** (53 s of 180 s; unit 1867 passed, frontend 893 passed).
- `./run verify` on `2c1d080`: **GREEN**, exit code 0 (361 s of 1200 s) — unit 1886 passed, frontend 893
  passed, 83 fixture arms passed, 0 failed; 50 of 53 executable rules proven able to fail (unchanged — no
  rule added); live branch protection matched `ops/github/ruleset.json`. **`py-test-container` was
  skipped** (arm64, `RISK-TEST-001`) and has to be observed in CI on amd64. Two earlier runs also ended
  `verify: GREEN`, but the exit code captured through the shell's `make` wrapper read 1; between runs a
  `./run check` once found the index stale with a clean tree (`RULE-IDX-001`), `make fix` rebuilt it,
  and the run above is the one whose exit code was read directly.

## Rollback

Safe. The image before this change (`bf3ae85`) verifies Argon2id and, finding `password_kdf_expand_at`
still in place, stays past its soak and writes Argon2id. Nothing this image writes is unreadable to it.
Never roll back to an image from before brief 0067 (passlib cannot read Argon2id: `500` at login).

## Deferred, with triggers

| Step | Trigger / date | Owner |
|---|---|---|
| Remove `Token.password_change_required` from the schema, with the SPA's `landingAfterLogin` branch and the `set.pw.required` banner | a public-surface contract of its own, after announcing it; earliest with M17 (old UI deleted) | maintainer |
| Delete the orphan `password_kdf_expand_at` row | once no image before brief 0079 is a rollback target | maintainer |
| Owner sign-off on the ledger edits (`RISK-DEP-003`, `RISK-TEST-003`) and the shim retirement — written by the implementing agent (`RISK-GOV-001`) | before merge | maintainer |
| Post-deploy: `python -m app.auth` on the host (one budget now); the scheme query still `$arg` only | first deploy of this change | operator |

# ADR 0052 — The verify budget comes down to 900 seconds

- **Date:** 2026-12-17
- **Status:** Accepted
- **Scope:** `tools/checks/budgets.conf` (`verify`), `.github/workflows/verify.yml` (`timeout-minutes`),
  `RULE-GATE-001`
- **Supersedes:** [ADR 0049](0049-the-verify-budget-is-1200-seconds.md)
- **Decided by:** the maintainer (Uli), 2026-12-17; issue #112

## Context

ADR 0049 raised the `verify` budget to 1200 s and named the way back down: make the gate parallel. On
2026-12-17 a run of #115 went red on `check`'s 180 s budget with nothing broken — the backend unit suite
alone had taken 94 to 177 s on GitHub's runner, and `gate-conformance` runs it a second time in its sandbox.
PR #117 runs the unit suite on every core (`pytest-xdist`, `-n auto`):

| Run | Unit suite on CI | `verify` on CI |
|---|---|---|
| #115 (serial) | 177 s | 991 s |
| #117 (parallel) | 57 s | 589 s |

## Decision

`verify=900`: the measured 589 s plus half again for a slow runner. `check` stays at 180 s, now with the
unit suite well inside it. The `verify` job's `timeout-minutes` follows the budget, as ADR 0049 requires:
20 (15 for the budget, 5 for checkout, toolchain and image build).

## Consequences

- A merge on `main` waits about 10 minutes for `verify` before the deploy, down from up to 20.
- The fixture arms of `gate-conformance` still run one after another; they are the largest remaining part.
  Running them in parallel sandboxes is the next step if the gate grows again. Re-open trigger: `verify`
  on CI over 750 s.

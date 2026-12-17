# ADR 0051 — Python 3.13 and Node 26 as the declared runtimes

- **Date:** 2026-12-17
- **Status:** Accepted
- **Scope:** `tools/versions.env`, `backend/Dockerfile`, `backend/Dockerfile.test`, `backend/pyproject.toml`,
  `frontend/Dockerfile`, `tools/fixtures/negative.sh`
- **Brief:** [0078](../briefs/0078-dependency-bump-2026-12.md)

## Context

`tools/versions.env` declared Python 3.12 and Node 20 (ADR 0002). Node 20 left support in April 2026, so
the frontend was built on an unsupported runtime. Dependabot proposed Python 3.13 (#107) and Node 25
(#51); Node 25 is an odd release whose support ended in June 2026.

## Decision

The backend runs on `python:3.13-slim` and the frontend builds on `node:26-alpine`, both pinned by digest
as before. Node 26 is the active LTS line. Python 3.13 rather than a newer one, because it is the version
Dependabot tested against the current dependency set and the native wheels the backend relies on
(`argon2-cffi-bindings`, abi3) install on it without a compiler.

## Alternatives considered

- **Node 25, as proposed** — already out of support. Rejected.
- **Node 24** — supported until 2028, but older than what development machines run; 26 is LTS now.
- **Python 3.14** — not yet proposed by Dependabot and not tried against the pinned set; a later step.

## Consequences

- `make bootstrap` provisions a 3.13 virtualenv; an existing 3.12 one makes `make doctor` warn until it is
  rebuilt (`rm -rf backend/.venv && make bootstrap`).
- mypy checks against 3.13 (`pyproject.toml`).
- The `RULE-TI-002` and `RULE-DEP-004` fixtures name 3.13.

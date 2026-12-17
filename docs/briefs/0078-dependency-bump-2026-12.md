# Change Impact Brief 0078 — The December dependency sweep: Python 3.13, Node 26, Tailwind 4, vue-router 5

| Field | Value |
|---|---|
| **Requested outcome** | Uli, 2026-12-17: take every open Dependabot pull request and finish them. Thirteen were open; eleven dated from September and were 158 commits behind `main`, and none of the pip ones regenerated the hashed locks (`RULE-DEP-005`). They land here as one change made on today's `main`, and the thirteen pull requests are closed as superseded — except `bcrypt` 5 (#53), which is closed **without** being taken (below). |
| **Owning unit** | `be/app` (dependencies, the runtime image), `fe/shared` (`style.css`, the build), `ops` (CI workflows, `tools/versions.env`), `gate` (`tools/fixtures/negative.sh`) |
| **Applicable contracts** | [`AGENTS.md`](../../AGENTS.md) §5 and the meta-rule (`tools/versions.env`: a runtime version moves together with its Dockerfiles, the rule's fixture and a decision record); [`frontend/AGENTS.md`](../../frontend/AGENTS.md); [`docs/task-interface.md`](../task-interface.md) `make lock`. |
| **Governed by** | [ADR 0051](../adr/0051-python-3-13-and-node-26.md) (new: the runtime versions). [ADR 0002](../adr/0002-python-interpreter-provisioning.md) (`tools/versions.env` is the source of truth), [ADR 0034](../adr/0034-the-lock-must-match-the-intent.md) (the lock follows the intent), [ADR 0004](../adr/0004-pin-transitive-mcp.md) (`mcp` stays below 2.0), [ADR 0042](../adr/0042-the-new-ui-coexists-behind-a-switch.md) (the old UI keeps working). |
| **Rule IDs introduced** | None. The `RULE-TI-002` and `RULE-DEP-004` fixtures move from 3.12 to 3.13 with the version they guard. |
| **Entry points** | `backend/requirements.txt`, `backend/requirements-dev.txt`, both `.lock` files, `backend/Dockerfile`, `backend/Dockerfile.test`, `backend/pyproject.toml` (mypy's `python_version`), `frontend/Dockerfile`, `frontend/package.json` and its lock, `frontend/postcss.config.js`, `frontend/src/style.css`, eleven `.vue` files of the old interface (utility renames), `.github/workflows/verify.yml` and `decay-review.yml`, `tools/versions.env`. |
| **Affected public surfaces** | None intended. The REST/MCP snapshots, the SPA routes and storage keys are unchanged (`make check` `surfaces` green). |
| **Known dependents** | Every backend route, through the interpreter and `mcp`; every page, through the CSS build and the router. |
| **Uncertain / dynamic areas** | **Tailwind 3 → 4** rewrites the CSS engine. The theme stays in `tailwind.config.js` (loaded with `@config`), because the official upgrade tool inlined `tokens/tailwind-tokens.js` into `style.css` and deleted the config, which would have cut `tokens/tokens.json` off from Tailwind. Compared selector by selector against the v3 build of the same commit: every `rw-*` utility and every `dark:` variant is still generated; what differs is v4's own (hover variants wrapped in `@media (hover: hover)`, `outline-none` → `outline-hidden`, bare `rounded` → `rounded-sm`, renamed by the tool with identical output). Two v3 defaults are kept on purpose in `style.css`: the gray-200 default border colour and the pointer cursor on buttons (the new UI already sets its own, `rw-base.css`). Rendering is not tested (`RISK-TEST-004`). **vue-router 5** needs Pinia 3 and Vite 7 (its optional peers, which npm enforces once present); the router file uses only `createRouter`, `createWebHistory` and a `beforeEach` returning a location, which 5 keeps. **Python 3.13**: the `argon2-cffi-bindings` abi3 wheels install on 3.13 as on 3.12; the container tier proves the image. |
| **Analogous implementations** | [Brief 0028](0028-python-dependency-bump-2026-09.md) — the last Dependabot sweep, one change with its locks. |
| **Delivery Pattern** | **Security or Operability Change** — dependency maintenance. |
| **Required tests** | The full `make verify`, including the container tier on the new images; the frontend build, 893 frontend tests and lint. |
| **Intended scope** | As listed. **Not** in scope: `bcrypt` (load-bearing at 4.0.1 until brief 0067's contract step removes it entirely, see `requirements.txt` — the same reason brief 0028 left it); Vite 8; any change of look. |
| **Base revision** | `4688574` (`main`, PR #114 merged), branch `deps/2026-12-bump` |

## What moves

| Package / image | From | To | Dependabot PR |
|---|---|---|---|
| `mcp` | 1.29.0 | 1.30.0 | #57 |
| `ruff` | 0.16.1 | 0.16.8 | #59 |
| `mypy` | 2.3.0 | 2.3.1 | #52 |
| `python` base image | 3.12-slim | 3.13-slim (digest from #107) | #107 |
| `astral-sh/setup-uv` | v10.1.0 | v10.4.2 | #108 |
| `node` build image | 20-alpine | **26**-alpine (#51 proposed 25) | #51 |
| `nginx` image | `72ba65e` | `25a0ee1` (2026-12-09; #61's `df221db` was from September) | #61 |
| `vue` | ^3.5.12 | ^3.5.43 | #50 |
| `axios` | ^1.7.7 | ^1.20.0 | #56 |
| `vue-router` | ^4.4.5 | ~5.3.1 | #60 |
| `@vitejs/plugin-vue` | ^5.1.4 | ^6.1.1 | #54 |
| `tailwindcss` | ^3.4.14 | ^4.3.5, with `@tailwindcss/postcss`; `autoprefixer` removed (v4 prefixes itself) | #58 |
| `pinia` | ^2.2.4 | ^3.0.4 (required by vue-router 5) | — |
| `vite` | ^5.4.10 | ^7.3.8 (required by vue-router 5) | — |
| `bcrypt` | 4.0.1 | **unchanged** | #53, closed |

Node 26 rather than 25: 25 is an odd release, out of support since June 2026, and 20 left support in
April 2026; 26 has been the active LTS since October 2026 and is what development machines run.

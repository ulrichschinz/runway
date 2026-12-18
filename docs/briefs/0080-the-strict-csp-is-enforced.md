# Change Impact Brief 0080 — The strict Content-Security-Policy is enforced

| Field | Value |
|---|---|
| **Requested outcome** | Uli, 2026-12-18: roll out the CSP decision. The strict policy (same origin for everything, no inline script or style, no `eval`) moves from `Content-Security-Policy-Report-Only` into the enforced `Content-Security-Policy`; `SHIM-WEB-001` is removed; FastAPI's interactive docs are turned off, as the maintainer decided on 2026-11-27 (PR #105, folded in here). Issue #113. |
| **Owning unit** | `ops` (`frontend/nginx.conf`), `be/app` (`app/main.py`), `gate` (`rules/shims.yaml`, `rules/route-guards.toml`) |
| **Applicable contracts** | [`AGENTS.md`](../../AGENTS.md) §5 (public surfaces) and the meta-rule; `RULE-OPS-005` (edge headers), `RULE-SEC-001` (every served route declares its guard). |
| **Governed by** | [ADR 0048](../adr/0048-container-hardening-and-the-browser-edge.md) (the browser edge; updated with a dated note). |
| **Rule IDs introduced** | None. `RULE-OPS-005` already requires the strict policy enforced once `SHIM-WEB-001` is gone (`tools/checks/edge_headers.py`). |
| **Entry points** | `frontend/nginx.conf` (one `Content-Security-Policy` header, the report-only one gone), `backend/app/main.py` (`docs_url=None`, `redoc_url=None`), `rules/route-guards.toml` (`GET /docs`, `GET /docs/oauth2-redirect`, `GET /redoc` removed). |
| **Affected public surfaces** | **Two pages go away:** `/api/docs` and `/api/redoc` (and `/docs/oauth2-redirect`) now return 404. They were a convenience for the maintainer alone and are not part of the API schema, so `ops/surfaces/openapi.json` is unchanged (`make surfaces ARGS=--update` wrote no change to it); `GET /openapi.json` stays. Every browser response now carries the strict policy enforced. |
| **Known dependents** | Every page of both UIs (the policy), the post-deploy header check in `.github/workflows/deploy.yml`. |
| **Uncertain / dynamic areas** | **The soak was replaced by a browser pass.** `SHIM-WEB-001` asked for 14 days of normal use with the console open. Instead, on 2026-12-18, the built frontend image with the policy enforced was driven in front of a throwaway backend: every route of both UIs (`/inbox`, `/next`, `/waiting`, `/someday`, `/projects`, `/projects/Podcast`, `/all`, `/settings`, `/review`), light and dark, desktop (1440×900) and phone (412×915), in Chrome and in WebKit, logged in through the login form, with a row opened and the shortcuts sheet on each view and one capture — **144 views, 0 violations, 0 page errors**. The detector was checked on the same page: an injected inline script and a foreign image were both reported. What it cannot cover is a path nobody drove (a rare dialog, an MCP-only flow has no page). A violation shows in the console as `Refused to …`; the fix is a code change, or reverting this one header. **Tailwind 4** (brief 0078) generates only files; nothing inline. |
| **Analogous implementations** | [Brief 0076](0076-container-hardening-and-the-browser-edge.md) — the headless pass under the enforced policy that introduced the report-only phase. |
| **Delivery Pattern** | **Security or Operability Change**, with one public-surface removal (the docs pages). |
| **Required tests** | `make verify` (`RULE-OPS-005` now in its post-shim state, `RULE-SEC-001` without the docs routes, `frontend/tests/cspBuild.test.js`), the container tier in CI, and the post-deploy header check. |
| **Intended scope** | As listed, plus `docs/security.md`, `docs/threat-model.md`, ADR 0048. **Not** in scope: a reporting endpoint (none, as before), HSTS (Traefik). |
| **Base revision** | `a11cb95` (`main`), branch `security/enforce-strict-csp` |

## Rollback

Put the previous header pair back in `frontend/nginx.conf` (the strict policy as
`Content-Security-Policy-Report-Only`, the subset as `Content-Security-Policy`) together with the
`SHIM-WEB-001` entry, or roll the frontend image back to the previous `:<commit-sha>`. Nothing is
stored differently; the backend's docs pages come back with its previous image.

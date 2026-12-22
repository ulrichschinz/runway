# Change Impact Brief 0081 — The frontend compose block is hardened

| Field | Value |
|---|---|
| **Requested outcome** | The frontend switch step of [brief 0076](0076-container-hardening-and-the-browser-edge.md), ordered by Uli on 2026-12-22: the deploy compose runs the frontend as `10002:10002` on a read-only root with no capabilities, and `SHIM-OPS-002` goes before it expires on 2026-12-31 and stops the gate. |
| **Owning unit** | `ops` (`ops/deploy/docker-compose.yml`, `tools/checks/deploy_compose.py`, `tools/checks/container_hardening.py`, `tools/fixtures/negative.sh`, `rules/shims.yaml`, `rules/ledger.yaml`) |
| **Applicable contracts** | [`AGENTS.md`](../../AGENTS.md) §5 (container images, the rollback target), §6 (governance files) and §9 (the meta-rule). |
| **Governed by** | [ADR 0048](../adr/0048-container-hardening-and-the-browser-edge.md) (updated with a dated note). |
| **Rule IDs introduced** | None. `RULE-OPS-004` loses its frontend exception, and with it the code that only that exception used. |
| **Entry points** | The `frontend` service in `ops/deploy/docker-compose.yml`: `user:`, `read_only: true`, `cap_drop: [ALL]`. |
| **Affected public surfaces** | None. No route, header, variable or image changes. |
| **Known dependents** | The deploy (the backend image bakes this file, ADR 0032), and rollback: see below. |
| **Uncertain / dynamic areas** | **The precondition was read on the host on 2026-12-22**, on the deploy of `a00c448`: the frontend is healthy as uid and gid 10002, `CapEff` is 0, `NoNewPrivs` is 1, `docker diff` lists no write outside the `/tmp` tmpfs, and the applied compose has the SHA-256 of this repository's. So the switch removes only what the process does not use. What a request nobody made could need stays unseen; the config directs every nginx temp path to `/tmp`. |
| **Analogous implementations** | [Brief 0080](0080-the-strict-csp-is-enforced.md) — the same end of a dated shim. |
| **Delivery Pattern** | **Security or Operability Change**, the contract step of an expand/switch pair. |
| **Required tests** | `make verify`. Fixtures `OPS-004-early-front` and `OPS-004-front-shim-gone` described the shim and are replaced by `OPS-004-front-caps` and `OPS-004-front-no-user`, which put the old shape back one line at a time; `OPS-004-root-user` and `OPS-004-zero-pad` now edit the declared `user:` line. The container tier (CI) already runs the image under these flags (step 7) and under both older blocks (step 6). |
| **Intended scope** | As listed, plus `docs/operations.md` and `docs/threat-model.md`. **Not** in scope: the backend (`SHIM-OPS-001`, issue #111). |
| **Base revision** | `a00c448` (`main`), branch `security/frontend-compose-switch` |

## Rollback

Pin `RUNWAY_SHA` to any commit from brief 0076 on: those frontend images start under this block. Going back
further needs that commit's compose as well ([docs/operations.md](../operations.md#rolling-back)).

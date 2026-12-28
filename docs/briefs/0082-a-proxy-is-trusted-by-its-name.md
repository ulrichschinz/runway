# Change Impact Brief 0082 — A proxy is trusted by its name, not by an address that moves

| Field | Value |
|---|---|
| **Requested outcome** | Ordered by Uli on 2026-12-28: the login limiter's source tier survives a deploy. On that day the production log had carried `login request from an undeclared proxy` since the restart of 2026-12-22; one of the two addresses in `TRUSTED_PROXIES` belonged to another application's container. This is the deferred item *Pinning the proxy addresses* of [brief 0069](0069-the-login-budget-is-reserved-before-the-work.md), whose trigger was that warning. |
| **Owning unit** | `be/leaves` — `backend/app/rate_limit.py`. `be/composition-root` — `backend/app/main.py` (the background lookup). |
| **Applicable contracts** | [`AGENTS.md`](../../AGENTS.md) §5 (environment variables) and §6 (governance files). |
| **Governed by** | [`docs/security.md`](../security.md), *Login throttling*; `RISK-SEC-003`, `RISK-OPS-007`. |
| **Rule IDs introduced** | None. |
| **Entry points** | `POST /auth/login`, `PUT /auth/password` and the MCP budget, all through `rate_limit.trusted_networks` and `source_of`. |
| **Affected public surfaces** | **Env var, additive:** `TRUSTED_PROXIES` also accepts `dns:<container name>`. Addresses and networks mean what they did, and any other text is still an ignored entry. No route, schema or audit row changes. |
| **Known dependents** | `backend/app/routers/auth.py` and `backend/app/mcp_gate.py`, unchanged: `trusted_networks` keeps its signature. |
| **Uncertain / dynamic areas** | Whether the names resolve in production: read on the host on 2026-12-28, both do, from inside the backend container, in under 10 ms. The lookup is the process's first use of DNS (`RISK-OPS-007` and the threat model's section 5 say so). |
| **Analogous implementations** | `audit.watch_size` — a background task the lifespan starts and cancels. |
| **Delivery Pattern** | **Security or Operability Change**, additive. |
| **Required tests** | `TestProxiesDeclaredByName`, `TestAMovedOuterProxyIsNotOneSourceForEveryone`; `make verify`. |
| **Intended scope** | As listed, plus README, `docs/operations.md` and the compose file's comment. **Not** in scope: the host's `.env`, an operator step after the deploy. |
| **Base revision** | `ef665ed` (`main`), branch `security/proxies-by-name` |

## Decisions

- **Names, not fixed addresses.** `traefik-public` is an external network and Traefik's compose file is not
  in this repository, so a fixed address for both needs a change on the host. Trusting the subnet needs none,
  but would believe a header written by any application on it.
- **All names or none.** With nginx known and Traefik not, the walk through `X-Forwarded-For` stops at
  Traefik's address and every client shares one budget of 30. So one unresolved name turns the source tier
  off, which is the known safe state, until the next lookup.
- **The same hole existed with addresses.** A moved Traefik behind a still-listed nginx made everybody one
  source. `source_of` now treats a private hop that has more of the chain to its left as a moved proxy. The
  price: a client on a private network that writes its own `X-Forwarded-For` escapes the source tier, and
  meets the account and global budgets only, as such a client directly at the backend already did.
- **An old address is dropped, not kept, when a lookup fails.** Docker may have handed it to another container.
- **What remains:** for up to 15 seconds after a recreate the old address is trusted and the new one is not.

## Rollout and rollback

Deploy first, then set `TRUSTED_PROXIES=dns:traefik-traefik-1,dns:runway-frontend-1` on the host and restart
the backend ([docs/operations.md](../operations.md#the-login-budget)). An older image ignores the names and runs
without the source tier; list addresses for as long as one runs.

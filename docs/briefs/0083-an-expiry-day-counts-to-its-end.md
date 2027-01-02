# Change Impact Brief 0083 — An expiry day counts to its end

| Field | Value |
|---|---|
| **Requested outcome** | Reported on 2027-01-02: set "Fällig", then "Läuft ab", and the detail says "Dieses Todo gibt es nicht mehr". Setting the two in either order, or together, keeps the todo; a date that would delete it at once is refused with a message. |
| **Owning unit** | `be/services` — `backend/app/services/task_service.py`. Also `be/adapters/task` (`task_runner.py`, one read-only command), `be/leaves` (`models.py`, a description), `fe/shared` and `fe/tasks` (the message in the detail). |
| **Applicable contracts** | [`AGENTS.md`](../../AGENTS.md) §3 and §5; [`backend/AGENTS.md`](../../backend/AGENTS.md); [`frontend/AGENTS.md`](../../frontend/AGENTS.md). |
| **Governed by** | [ADR 0019](../adr/0019-the-taskwarrior-argv-boundary.md) (the argv boundary), [ADR 0007](../adr/0007-frontend-test-scope.md) (frontend logic is tested in `shared/`). |
| **Rule IDs introduced** | None. |
| **Entry points** | `POST /tasks` and `PUT /tasks/{uuid}`, their two MCP tools, and the web UIs on top of them, all through `task_service._expiry`. |
| **Affected public surfaces** | **REST and MCP, behaviour of `until`:** a day without a time is stored as its last second instead of its first; a moment already past is a 400 instead of a 200 or 201 with a deleted task; a value the server cannot resolve is a 400. The description of the field says so (OpenAPI snapshot). No shape, route or tool name changes. |
| **Known dependents** | The web UI reads the stored stamp as a day (`dayOf`) and shows the same day as before. |
| **Uncertain / dynamic areas** | `BLIND-TASK-001`: what the binary does with `until` and with `calc` is known through the container tier only. |
| **Analogous implementations** | [Brief 0074](0074-a-date-value-is-one-word.md) — the grammar every date value passes first, unchanged here. |
| **Delivery Pattern** | **Bug Fix**, recorded in [`docs/operations.md`](../operations.md). |
| **Required tests** | `backend/tests/unit/test_until.py` (the reported sequence over HTTP, 45 cases red before the fix); `TestUntil` in `backend/tests/container/test_real_task.py` (the same against the binary, in UTC and Berlin); `untilError` in `frontend/tests/detailFields.test.js`; `make verify`. |
| **Intended scope** | As listed. **Not** in scope: tasks already stored with an `until` at midnight, which still go at the start of that day until the date is set again; a list of deleted tasks. |
| **Base revision** | `ad66589` (`main`), branch `fix/until-vanishes` |

## Cause

Taskwarrior deletes a pending task by itself once its `until` has passed, on the next read, and it reads a
bare `YYYY-MM-DD` as that day's first moment. "Expires today" was therefore over before it was typed: the
read-back inside the same `PUT` already returned `status: deleted`, and the web UI dropped the row. `due`
plays no part; it is only what people set first. An expiry *on* the due day was wrong as well: the task went
at midnight, before the day it was due on.

## Decisions

- **Only `until` moves to the end of the day.** `due`, `scheduled` and `wait` keep Taskwarrior's first
  moment: for them it is the right reading, and the lists compare days.
- **A word that means a day is a day** (`today`, `friday`); one with its own time (`9am`, `now+3d`, `eom`)
  is kept as it is. So is a full timestamp, midnight included.
- **The moment checked is the moment written.** The value is resolved first and sent as a UTC stamp, so the
  binary cannot read it differently from the check. Words are resolved by the binary's own `calc`, which
  writes nothing. Its grammar is narrower than a date field's in places, hence timestamps are read here and
  anything left unresolved is refused.
- **A past date is refused, not accepted as "delete".** Deleting has its own command, and a mistyped year is
  the likelier reading. The web UI says it in German before sending.

## Rollback

The previous image reads the stored stamps as they are. Nothing is migrated.

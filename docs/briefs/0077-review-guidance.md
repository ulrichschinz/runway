# Change Impact Brief 0077 — Rückblick, geführt

| Field | Value |
|---|---|
| **Requested outcome** | Uli's feedback on the Rückblick (screenshot of 2026-12-04): "nirgends etwas abhaken" — the only tick control was the mono step number "01", nothing showed progress or what to do next, and "Rückblick abschließen" sat under some eighty struck done rows. The page becomes a **guided checklist that always hands you the next thing to do**: real round tick rings (24 px), a tally of six ink strokes and "4 von 6 abgehakt", one "Jetzt dran" card with the actions (into the list, "✓ Abhaken", "später"), a cursor that only moves forward on the person's own actions, a **return bar** in the lists during the review's visit there ("✓ Abhaken & zurück"; from the keyboard `g r`, Enter), and an honest finish that holds all week — a full review earns a coral ink underline under *sortiert*, a partial one is recorded and names the steps left open. Finishing stays allowed with steps open (Uli's decision). Frontend only. |
| **Owning unit** | `fe/tasks` — `tasks/views/ReviewPage.vue` (rewritten); new `tasks/review/ReviewTrail.vue` (the bar) and `tasks/reviewProgress.js` (the progress record, its mutations, `reviewStepsOf`); `tasks/components/ListFrame.vue` (the bar, async, in the frame's `trail` slot); `tasks/listState.js` (`reviewChecked` removed); `tasks/stores/gtd.js` (`reviewAge` moves out, below); `tasks/panels/MarginPanels.vue` (Heute without the lens on `/review`); `tasks/panels/ReviewPanel.vue` (its texts from the review table). `fe/projects` — `projects/ProjectsPage.vue` (the bar, async). `fe/layout` — `layout/AppFrame.vue`, `layout/PhoneDock.vue` (a `trail` slot each). `fe/shared` — `shared/weeklyReview.js` (the rules), `shared/gtdRules.js` (`reviewAge`, `reviewAgoKey` moved out), `shared/browserStorage.js` (the key and its purge), `shared/messages.review.de.js`, `shared/messages.de.js`. `tests` — `weeklyReview.test.js`, `strings.test.js`, `browserStorage.test.js`, `gtdRules.test.js`. `ops` — `ops/surfaces/spa.json`, `ops/structure-baseline.toml`. `docs` — this brief, [`build/m18-review/`](../design/2026-10-31-unified-ui/build/m18-review/README.md). |
| **Applicable contracts** | [`AGENTS.md`](../../AGENTS.md) §3–§5; [`frontend/AGENTS.md`](../../frontend/AGENTS.md): new layout code imports no feature (the two slots take no prop and import nothing); features never import features (`fe/projects` → `fe/tasks` is the recorded exception the bar uses); storage only through `src/shared/browserStorage.js`, the key declared with its class and purged on logout; tests cover the pure logic. |
| **Governed by** | [ADR 0007](../adr/0007-frontend-test-scope.md) (pure logic tested, no mounting). [ADR 0042](../adr/0042-the-new-ui-coexists-behind-a-switch.md) (the old UI untouched). [ADR 0050](../adr/0050-local-browser-data-on-logout.md) (account data under `…:{account}`, removed by an explicit logout, locked by a 401). |
| **Rule IDs introduced** | **None.** `ops/structure-baseline.toml` raises two fan-in values (`RULE-ARCH-003`), each with a dated comment (RISK-GOV-001: not an independent approval): `layout/ui/PillButton.vue` 10 → 11 (the bar's one action) and `shared/dates.js` 8 → 9 (`weeklyReview.js` now computes the review's age and next day). `InkStrike.vue` stays within its recorded value. A fifth importer of `shared/sections.js` was avoided by keeping `followUpCounts` in the store. |
| **Entry points** | `ReviewPage.vue` (route `/review`, lazy); `ReviewTrail.vue` (async in `ListFrame.vue`'s and `ProjectsPage.vue`'s `trail` slot); `reviewProgress.js` (`load`, `tick`, `untick`, `later`, `activate`, `startTrip`, `endTrip`, `returnDone`, `finish`, `restart`, `useReviewProgress`, `reviewStepsOf`, `reviewAgeOf`; the key resolved as `forAccount(KEY.review, accountOf())`); `shared/weeklyReview.js` (`reviewCounts`, `reviewSteps`, `activeStep`, `reviewProgress`, `progressLine`, `finishLine`, `cardActions`, `cursorAfter`, `reviewPhase`, `finishedView`, `nextReviewDay`, `restoreProgress`, `emptyProgress`, `finishedProgress`, `onTarget`, `trailFor`, `reviewAge`, `reviewAgoKey`, `reviewHead`, `doneShown`); `shared/browserStorage.js` (`KEY.review`, `purgeAccount`). |
| **Affected public surfaces** | **One: a new localStorage key `review:{account}`** (class DRAFT, account-bound), snapshotted by `make surfaces ARGS=--update` into `ops/surfaces/spa.json` `local_storage_keys`. No route, API, env var or MCP change; the review is still `POST /gtd/review {kind: weekly}` through the outbox. |
| **Known dependents** | `./run impact` before the code: `shared/weeklyReview.js` → `ReviewPage.vue`; `tasks/listState.js` → `AllPage.vue`, `NextPage.vue`, `ReviewPage.vue`; `tasks/components/ListFrame.vue` → the five list pages and `ProjectPage.vue` → `router/index.js` → `main.js`; `layout/AppFrame.vue` → `SettingsPage.vue`, `ProjectsPage.vue`, `ListFrame.vue`, `ReviewPage.vue`. After it: `weeklyReview.js` → `ReviewPage.vue`, `ReviewPanel.vue`, `ReviewTrail.vue`, `reviewProgress.js`; `reviewProgress.js` → `ReviewPage.vue`, `ReviewTrail.vue`; `ReviewTrail.vue` → none the index can see (`BLIND-FE-002`). |
| **Uncertain / dynamic areas** | **`BLIND-FE-002`** — `ReviewPage.vue` and `ReviewTrail.vue` are reached only through `import()`. **F13** — `./run impact` credits no frontend test; the protecting tests are named below. **`RISK-TEST-004`** — rendering, motion and focus are driven on the harness and shot, not mounted. **Runway steps cannot be ticked by hand:** a deliberately kept Inbox item or stuck project makes a full review (and the underline) impossible; the card says so once visited, and finishing stays allowed. **Cross-tab:** no sync, the last writer wins; the record is read again on every mount of the page and the bar. **A failed outbox review op** keeps the finished card without "Nochmal durchgehen" until it is retried or dropped (the rail's "nicht gesendet" flags it); if the day changes first, the record goes stale and the page shows the checklist. **The underline is per browser**: another device shows "recorded elsewhere" (ring, no underline). **`stalled`** — step 4 reads the snapshot's reading (`withSnapshot`), which can differ from the server's for a project whose only todo is in the tickler (`projectStalled` reads `hidden` from the overview) until the next refresh. |
| **Analogous implementations** | `tasks/components/TaskLine.vue` (`.tick`: the ring and the coral fill), `tasks/components/InkStrike.vue` (the stroke, reused with string seeds `review-N`, `review-seg-N`), `tasks/components/SectionList.vue` (strike then collapse, reduced motion), `tasks/captureDraft.js` (a per-account DRAFT record through `browserStorage.js`), `tasks/panels/TodayPanel.vue` ("x von y once per screen"), PhoneDock's lazy `MoreSheet` (a chunk out of the entry). |
| **Delivery Pattern** | **New Capability**, touching one public surface (`spa.json`: a new storage key, additive). |
| **Required tests** | `frontend/tests/weeklyReview.test.js` (9 → 59 cases): `reviewCounts`; step 4 live through `withSnapshot` (open → a `next` todo added → ok → removed → open); `reviewSteps` kinds, go labels, short names, `until`, hand ticks on 1 and 4 ignored; `activeStep`/`reviewProgress` incl. **the cursor staying on 3 when the Inbox reopens**, wrap at 7, cursor on a done step, all done, marks; `cursorAfter`; `progressLine`, `finishLine`; `cardActions` (four rows, the swap after a visit, no "später" for the last open step); `reviewPhase` (all week after a review, restart, `justFinished`); `finishedView` (full, partial, not landed, elsewhere); `nextReviewDay`; `restoreProgress` (unknown, none, stale on garbage/version/since/age, cleaning, old trip and trip to 6 dropped, finished all week, due again, pending, same-day stamp with a pending op); `onTarget`; `trailFor`; `reviewAge` and `reviewAgoKey` (moved here with their tests from `gtdRules.test.js`). `frontend/tests/strings.test.js`: every key the new rules return, the literal list, and that `notice.review` and the six `m.review*` keys left the entry table. `frontend/tests/browserStorage.test.js`: `review:{account}` is DRAFT and account-bound, resolves per account, purged by logout, kept on a 401 lock. |
| **Intended scope** | The files above. **Not** in scope: the backend and API; the old UI; the Heute done list's strike over a wrapped title (Uli's screenshot; separate follow-up); a cross-tab sync of the record. |
| **Base revision** | `9cbd1d5` (`main`, PR #104 merged), branch `feat/review-guidance` |

## Design

- **Two kinds of step.** runway's own — 1 Inbox leeren, 4 Projekte: jedes hat eine nächste Aktion — tick themselves
  while their condition holds and can never be ticked by hand (a stored hand tick on 1 or 4 is ignored); the person
  ticks 2, 3, 5, 6. **Both runway steps react to local edits at once:** step 1 reads `gtd.inbox`, step 4 reads
  `gtd.projects`, the overview with the snapshot's `stalled` (`withSnapshot`, unconfirmed outbox writes applied) — a
  next action added on Podcast's page un-stalls it without a refresh (shot 12). `reviewCounts` reads `gtd.projects`,
  never the raw overview.
- **The cursor only moves forward on the person's actions** (`cursorAfter`): ticking the active step, "später" and a
  satisfied trip move past it; picking a runway row or starting a trip moves onto it; a collapsed row's tick does not
  move it. A step that opens again behind the cursor (a capture during the review) stays a plain open row until the
  cursor wraps round; the finish hint names it.
- **The rings** are 24 px, larger than a todo's 18 px on purpose, so there is an obvious round thing to tick; runway's
  open steps have a dashed ring ("prüft runway · hakt sich ab, sobald …"); done is coral with a drawn check and the
  title struck with the same ink as a done todo. Every hit is `role="checkbox"`; runway's are `aria-readonly`.
- **One meter on the screen:** "4 von 6 abgehakt" with a tally of six ink strokes (hairline open, a 2 px dark line
  for "Jetzt dran", a seeded coral stroke when done). On `/review` the margin's Heute keeps its done list but drops the
  lens and "x von y" (`MarginPanels.vue`, TodayPanel's own rule), which also frees the WebGL canvas.
- **The "Jetzt dran" card** holds the only coral button of the checklist: "{Liste} →" before a hand step's list was
  visited, "✓ Abhaken" after; runway's step only goes; "später" unless it is the only open step. Ticking it: ring,
  check and ink settle, a hold, the card collapses and the next one opens (tokens' durations, ~760 ms), the focus
  follows; one `advancing` flag stops a double click ticking two steps; reduced motion changes at once.
- **The return bar.** Leaving through a step's way into its list starts a trip (`review:{account}`.`trip`, 3 h). Every
  ListFrame page and Projekte render `ReviewTrail` into AppFrame's new `trail` slot: the very bottom of the page
  column after the notice and the capture line (so neither moves it), in the phone dock under the notice. On the
  step's list (or below it, `/projects/Podcast`) a hand step shows "✓ Abhaken & zurück"; off it, or for an open runway
  step, the quiet "Zurück zum Rückblick"; a runway step satisfied during the trip turns coral, "Zurück zum Rückblick →".
  × ends the trip. Any mount of `/review` ends the trip; **the keyboard path is the existing `g r`**: the focus lands
  on the card's "✓ Abhaken", so `g r`, Enter ticks what you just reviewed (shots 06, 07). The shortcuts sheet is
  unchanged.
- **Finishing** writes `{v:1, finished:{day, at, open}}`, sends the review through the outbox and plays a short
  ripple over the ticked rings; the page then shows the **finished card all week** (`reviewPhase`): a full review
  with a coral ring and the hand-drawn underline under *sortiert* (drawn once, at rest on every later visit); a
  partial one with the coral ring and check drawn, not filled (it was recorded), and "offen gelassen: …"; a review recorded elsewhere (Claude through MCP, another
  device) with the ring and no underline. "Nochmal durchgehen" appears once the stamp has landed and no review op
  waits (`finishedView.canRestart`); it shows the checklist but writes nothing until the first step is ticked, visited
  or put off, so an untouched restart leaves the finished card in place for the next visit.
- **The margin's Rückblick panel never contradicts a running review** (critic round 1): while a review runs (a hand
  tick or a visited list in the step record, `reviewStarted`) it
  says "Rückblick läuft. Jetzt dran: {Schritt}." with a "Weiter" `g r` pill instead of "Rückblick beginnen", and on
  wide screens it steps aside while the return bar shows (the bar carries the review there); in the phone's Mehr
  sheet, where the bar is hidden, it stays (shots 22a/b).
- **The bar on the phone** (and in a crushed docked column) reads "2/6 abgehakt" over the step's short name — the
  progress spelled as such, so it never reads as a position next to the Inbox stack's own "1 von 6".
- **A runway step that cannot tick:** once its list was visited and it is still open, its card adds "Bleibt offen,
  solange … Abschließen kannst du trotzdem." (`rs.1stay`, `rs.4stay`; shot 23b), so a deliberately kept Inbox item or
  stuck project does not leave the person guessing.
- **The finish stays above the fold** at 1440×900 with the first card open: with steps open the hint names only what
  is open (the "speichert den Zeitpunkt …" line shows once all are ticked), rows are 8 px tighter.
- **"Erledigt · letzte 7 Tage"** folds away by default (`reviewDoneOpen`, memory, in the lazy module), so the finish
  is under the steps where it can be seen.
- **Vocabulary:** *abhaken* for review steps, *erledigt* for todos — so `rs.doneNone` now says "nichts erledigt".

## Where this departs from 06 and from the design spec

- **06's step** (`06-kombination/web.css` `.step`, the mono "01 ✓") is dropped on purpose: it is where the invisible
  tick came from.
- **The card's secondary** ("✓ Abhaken" / "{Liste} →") is the default bordered pill, not `quiet`: a borderless mono-grey
  "Abhaken" next to the coral primary read as a label, not a button. The quiet finish pill likewise gets the border
  while steps are open.
- **The bar's shadow** is `--ar-shadow-md`, not `-xl`: at the bottom of the page `-xl`'s 80 px blur darkened the capture
  line.
- **`tasks/stores/gtd.js` changes** although the spec held it unchanged: `reviewAge` (read by the page, the bar and
  the margin panel only) moves into `weeklyReview.js` with `reviewAgoKey`, and the key is resolved in the lazy
  `reviewProgress.js` instead of a `reviewKey` export in `browserStorage.js` — the entry-budget offset below.
  `gtdRules.js` keeps `reviewDue` (the rail's ring); the store keeps `followUpCounts` (moving it too saved 78 B but
  made `reviewProgress.js` a fifth importer of `sections.js`).
- **Collapsed rows** have a 60 px minimum and 8 px padding (spec: 64, 10) and the list starts 16 px under the tally
  (spec: 22), so the finish fits above the fold at 900 px.
- **"später" on the phone** stays beside a lone primary; the primary takes the full line only when a secondary follows.
- **Plain arrival focus:** where nothing holds the focus on arrival (a fresh load, `g r` without a trip), it starts
  on the active card (`tabindex=-1`), so one Tab reaches its tick and the next its action (spec: the router's
  default, which left 14 Tabs through the rail).
- **On the phone** a done row hides its "abgehakt →" line (its list is a tab away), and an open step's title may wrap.
- **The shots** are in `build/m18-review/` (the task's name for this milestone; M17 is the old UI's removal).

## Budget (measured, `vite build`, gzip)

| Chunk | Before (`9cbd1d5`) | After |
|---|---|---|
| entry `index-*.js` | 133,195 B | 133,191 B (−4 B); after critic round 1 **133,169 B** (−26 B) |
| entry CSS | 13,556 B | 13,550 B |
| `ReviewPage` JS + CSS | 2,733 + 919 B | 4,582 + 2,769 B |
| `ReviewTrail` JS + CSS (new) | — | 1,296 + 1,192 B |
| `reviewProgress` (new) | — | 1,172 B |
| `weeklyReview` + review table (shared by page, bar, margin) | in `ReviewPage` | 3,449 B |
| `MarginPanels` JS + CSS | 1,764 + 793 B | 1,853 + 792 B; after round 1 2,139 + 846 B |
| after round 1: `ReviewPage` JS + CSS · `ReviewTrail` JS + CSS · `reviewProgress` (now with `weeklyReview` and the table) | | 4,704 + 2,873 · 1,233 + 1,233 · 4,498 B |

Entry code in this change (AppFrame, PhoneDock, ListFrame and `listState.js` are entry; the five list pages are
imported statically by `router/index.js`): **added** the AppFrame `trail` slot (desktop and the dock pass-through),
the PhoneDock slot, ListFrame's async `ReviewTrail` and its slot (with its preload list), `KEY.review` and the purge
entry; **removed** `reviewChecked`, `notice.review` and the six `m.review*` texts (now in the lazy review table, which
ReviewPanel loads with `addMessages`), the store's `reviewAge` computed, and `gtdRules`' `reviewAge` and
`reviewAgoKey`. The first build measured 133,290 B (+95 B); the moves brought it to 4 B under the starting value —
a thin margin, stated as such. The entry is still ~0.07 kB over the plan's 130 kB, as it was before this change.

## Tests and evidence

- vitest: **891 passed** (52 files). The last two budget moves (`followUpCounts` back into the store, the key resolved
  in `reviewProgress.js`) came after the shots; they change no behaviour, and a smoke drive after them (tick, reload,
  the record restored under `review:1`, the bar on Warten auf) passed without console errors. `make check`: **GREEN** (after `make fix` rebuilt the index). `make surfaces`:
  `spa.json` gains `review:{account}`, nothing else.
- Local environment, not the change: the first `make check` failed `RULE-TEST-001` on
  `test_dependency_fixes.py` because the backend venv still held `python-multipart` 0.0.12 and the removed
  `python-jose`/`ecdsa` (it fails the same on `9cbd1d5`); `make bootstrap` and uninstalling the two stale packages
  made the venv match the lock.
- **Harness** (2026-12-04; backend :8091 over a scratch data root, Vite :5291, the 06 demo set; every shot and the
  order of the server changes in [`build/m18-review/README.md`](../design/2026-10-31-unified-ui/build/m18-review/README.md)):
  67 shots — fresh, mid-way, the bar on Nächste, Inbox, Projekte and Podcast (before and after a next action, with no
  refresh), off target, with a notice and the capture line, `g r` → focus on "✓ Abhaken" in all five viewports, Enter,
  the reopen behind the cursor, all six, finished full / partial / pending offline / elsewhere / later visit, the
  done fold, reduced motion, WebKit; desktop, narrow, phone, light and dark.
- **axe-core 4:** 0 serious or critical on `/review` and on `/next` with the bar (desktop light, phone dark).
- **Critic round 1** (score 7.5, "revise"; evidence in `build/m18-review/critic-r1/`), fixed and every shot retaken
  (82 now): the phone bar's "Inbox · 1 von 6" read as a position (now "1/6 abgehakt" over the name); the margin panel
  said "Rückblick beginnen" during a running review (now "läuft · Jetzt dran" and "Weiter", and it steps aside while
  the bar shows); the held card after "Abhaken & zurück" still offered "✓ Abhaken" (its actions fold at once); sticky
  touch hover (all hover fills behind `@media (hover: hover)`); the finish under the fold at 900 px; "später" alone
  on its own phone line; the partial finish's empty ring (now drawn coral); 14 Tabs to the card on a plain load;
  `justFinished` outliving the week in a long-lived tab (it holds the day, read only while it is today, cleared on a
  stale record); `rs.first` inside the `progressbar` (now a sibling); a runway step that cannot tick without saying
  why (`rs.1stay`/`rs.4stay`). vitest 891 passed; `make check` GREEN; axe 0 serious/critical (4 runs); focus after
  `g r` "✓ Abhaken" in all five viewports.
- **Critic round 2** (score 8.5, "ship"; evidence in `build/m18-review/critic-r2/`), all six minors fixed: a click on
  runway's own step while it is already the card now answers on screen — its dashed ring turns once and its line
  "prüft runway · hakt sich ab, sobald …" lights up (no pointer cursor there; shot 27); the margin says "Rückblick
  läuft" only once a hand step is ticked or a list visited (`reviewStarted`), never for a lone "später";
  "Nochmal durchgehen" writes nothing until the first step mutation (`restarted`, memory only, passed to
  `reviewPhase`), so a restart pressed by mistake and left alone gives the finished card and its underline back on the
  next visit (shots 28a/b); a plain load with all six ticked focuses the finish; each tally stroke stays inside its
  mark (six separate strokes on the phone, shot 15); the phone rows are calmer (runway's tag only on the card, the
  count link pulled up with its 44 px target kept: rows ~97 px, was 120–220); a Cmd/Ctrl/Shift/Alt or middle click
  on a row's link opens the other tab without starting a trip here. vitest 893 passed; `make check` GREEN; entry
  `index-*.js` **133,165 B** (only lazy code changed); `ReviewPage` 4,864 + 3,028 B.
- **Fixed after the shots:** a Tailwind `ring` utility drew a blue square round every tick ring (renamed); the
  section class `done` shifted the tally's done marks (renamed); the bar's `:global(…)` rules compiled to bare
  selectors that hid the whole dock with Mehr open (now an unscoped block); the bar in a narrow docked column; phone
  spacing and wrapping; the fold's chevron.

## Pre-checks

- `./run index` at `9cbd1d5` (it was stale); `./run map frontend/src/shared/weeklyReview.js` (`fe/shared`);
  `./run impact` on `ListFrame.vue`, `AppFrame.vue`, `weeklyReview.js`, `listState.js` (dependents above). After the
  code: `./run map frontend/src/tasks/review/ReviewTrail.vue` → `fe/tasks`; `boundaries`: 0 new cycles, 0 forbidden
  edges.
- The old UI is untouched: no file under `components/`, `views/`, `stores/` changes.

## Open points

- **`make verify`: GREEN** (2026-12-04, at `85ffbd5` with the index rebuilt, run alone: 376 s of the 1200 s budget,
  `gate-conformance` included). Earlier runs had not completed: two verifies at once starved the vitest workers, and a
  run straight after a commit, with the local index stale, aborted `gate-conformance` at the sandbox's own sanity
  check (most likely the stale index: after `make fix` the same command went green; not investigated further).

# Rückblick, geführt (brief 0077)

All shots were retaken after the critic's round 1 (same harness, same order; shots 22–26 are new). The critic's own
evidence is in `critic-r1/` and `critic-r2/` and shows the state before each round's fixes. After round 2,
`01-fresh-phone-*`, `02-midway-desktop-light` and `15-all-done-{phone-*,desktop-light}` were retaken on a freshly
seeded harness, and shots 27 and 28 are new.

Taken 2026-12-04 on an own harness: the backend (uvicorn) on **:8091** over a throwaway data root and users
database in the session's scratchpad, Vite on **:5291** with `/api` proxied to it (the stock config proxies to
:8000). User `demo`, seeded with the **06 demo set** (`shared/data/tasks.js`, dates shifted so 06's 31.10. is today;
comma tags split; context todos get `next`; started and completed todos as 06 has them): Inbox 5, Nächste 13 with one
due, Warten auf 4, Projekte 7 with **Podcast** stuck, Irgendwann 3, three done today, no weekly review recorded.
Installed Google Chrome and Playwright WebKit, driven by a scratch Playwright script (not committed) with real clicks
and keys; desktop 1440×900, narrow 1024×768, phone 412×915 @2x (mobile, touch); light and dark by the stored theme and
`prefers-color-scheme`. Each scenario starts in a fresh browser context, so its `review:{account}` record is its own.
The servers were stopped afterwards.

The drive changes the server as it goes, in this order: shot 04 captures "Idee aus dem Rückblick" (Inbox 6), shot 12
adds a next action to Podcast through its page, then the Inbox is emptied through the API (each todo done), shot 14b
captures one more and empties it again, and shots 17–20 record weekly reviews. So the counts differ between the early
and the late shots.

## Shots

| Shot | What it shows |
|---|---|
| `01-fresh-*` | first visit, nothing ticked: "0 von 6 abgehakt", six hairlines with the first dark, `rs.first` under the tally, step 1 (Inbox, runway's, dashed ring, "prüft runway · hakt sich ab, sobald die Inbox leer ist") as the "Jetzt dran" card with "Inbox leeren →" and "später"; the margin's Heute **without** the lens and "x von y" |
| `02-midway-*` | "später" on Inbox, then "✓ Abhaken" on Nächste and Warten auf from the card: "2 von 6", two coral ink strokes in the tally, both rows coral with a check and struck, muted "abgehakt →"; the card moved on to step 4 (runway's, "Steckt fest: Podcast"); step 1 stays a plain open row behind the cursor |
| `03-bar-next-*` | "Nächste durchsehen →" from the card: Nächste with the return bar at the very bottom of the page column (desktop, narrow) or in the dock under the notice (phone): ring, "Rückblick · 0 von 6 abgehakt", the step's title, coral "✓ Abhaken & zurück", ×; on the phone "0/6 abgehakt" over "Nächste"; the margin's Rückblick panel steps aside while the bar shows |
| `03b-mehr-open-bar-hidden-phone-*` | the dock's Mehr sheet open: the bar is hidden |
| `04-bar-next-notice-desktop-light` | a capture on Nächste during the trip: the notice and the capture line sit above the bar, which has not moved |
| `05-bar-offtarget-desktop-*` | then the rail to Irgendwann: the bar for step 2 off its list, only the quiet "Zurück zum Rückblick" (a step is never ticked from the wrong list) |
| `06-gr-focus-*` | back on Nächste, `g` `r`: the Rückblick, the trip ended, the focus on "✓ Abhaken" (now the card's primary: the list was visited) |
| `07-gr-enter-*` | then Enter: Nächste ticked, the card on step 3, "1 von 6" |
| `08-bar-inbox-*` | "Inbox leeren →": the Inbox with the bar for runway's step: dashed ring, the live "6 offen" (desktop), quiet "Zurück zum Rückblick"; narrow with the clarify panel docked shows ring, pill and × only (the bar's container query) |
| `09-runway-step-active-*` | a click on step 4's ring: it becomes the card, with "Projekte durchsehen →" |
| `10-bar-projects-*`, `11-bar-podcast-before-*` | the trip into Projekte, then Podcast's page: the bar stays (on target below `/projects`), dashed ring, quiet "Zurück" |
| `12-bar-podcast-backdone-desktop-light` | "Nächste Aktion festlegen" on Podcast, typed and sent (Alt+1 for the context, Enter): with no refresh the bar's ring is coral with a check, "runway hat abgehakt", and the pill is coral "Zurück zum Rückblick →" |
| `13-arrival-auto-desktop-light` | that pill: the Rückblick with step 4 done at rest and the card moved on past it ("1 von 6") |
| `14a-inbox-empty-on-arrival-desktop-light` | Inbox emptied: "2 von 6" before anything is ticked (steps 1 and 4 runway's), step 2 active |
| `14b-reopen-behind-cursor-desktop-light` | Nächste ticked (cursor on 3), then a capture lands in the Inbox and the page reloads: step 1 open again ("1 offen →", its tally stroke back to a hairline), **step 3 still "Jetzt dran"**, the finish hint names Inbox |
| `15-all-done-*` | all six: "Alle 6 abgehakt", six coral strokes, no card, "Alles durchgesehen." and the coral "Rückblick abschließen" |
| `16-finished-pending-offline-desktop-light` | the finish with the network off: the finished card and the underline, **no** "Nochmal durchgehen" (the review waits in the outbox; the rail says "1 nicht gesendet") |
| `17a-before-partial-finish-desktop-light`, `17b-finished-partial-desktop-light` | finishing with Irgendwann and Kalender open: the coral ring and check drawn, not filled, "offen gelassen: Irgendwann, Kalender", the next due day, no underline |
| `18-finished-elsewhere-desktop-dark` | another browser after that: "recorded elsewhere" — coral ring, no open line, no underline |
| `19-just-finished-full-*` | "Nochmal durchgehen", all six, finish: "Rückblick festgehalten.", "Der nächste ist ab Fr 11.12. fällig.", the coral ink underline under *sortiert*, the notice "Rückblick gespeichert" |
| `20-later-visit-full-desktop-*` | a reload after it: the same card, the underline at rest |
| `20b-done-open-desktop-*` | the folded "Erledigt · letzte 7 Tage · 10" opened: seven struck rows and "und 3 weitere · in Alle zeigen →" |
| `21-reduced-desktop-light-*` | reduced motion: mid-way and the bar, the same states without transitions |
| `21-webkit-desktop-light-*` | WebKit: mid-way and the bar |
| `22a-bar-margin-steps-aside-desktop-*` | a trip into Nächste: the bar at the bottom, the margin without its Rückblick panel (no second, contradicting call to action) |
| `22b-margin-review-running-desktop-*` | × on the bar: the panel is back and says "Rückblick läuft. Jetzt dran: Nächste." with "Weiter `g` `r`", never "beginnen" |
| `23a-bar-inbox-*` | the trip into the Inbox: on the phone "0/6 abgehakt" over "Inbox", under the stack's own "1 von 6" — the two no longer read alike |
| `23b-runway-step-stays-open-*` | "Zurück zum Rückblick": the Inbox card, visited and still open, adds "Bleibt offen, solange etwas in der Inbox liegt. Abschließen kannst du trotzdem."; on the phone "später" sits beside the lone primary |
| `24a-arrival-hold-desktop-light`, `24b-arrival-settled-desktop-light` | 200 ms after "✓ Abhaken & zurück": the ticked card holds with its ink and no buttons; then the card on Warten auf, the focus on its primary |
| `25-phone-tap-*` | a tap on a collapsed row's ring (Nächste): ticked, no grey hover fill left behind |
| `26-plain-load-two-tabs-desktop-dark` | a fresh load, keyboard only: the focus starts at the card, Tab 1 its tick, Tab 2 "Inbox leeren →" |
| `27-runway-nudge-desktop-light` | a click on the dashed ring of runway's step while it is already "Jetzt dran": the ring turns once and "prüft runway · hakt sich ab, sobald die Inbox leer ist" lights up; the live region says the same; no pointer cursor on that hit |
| `28a-restart-desktop-light`, `28b-restart-untouched-reload-desktop-light` | a full finish, "Nochmal durchgehen" (the checklist, the stored record still the finished one), then a reload without touching anything: the finished card and the underline are back |

`*` = `desktop-light`, `desktop-dark`, `narrow-light`, `phone-light`, `phone-dark` where present. Phone shots of the
Rückblick page are full-page.

## Checks during the drive

- **Focus after `g r`:** "✓ Abhaken" in all five viewports (read from `document.activeElement`).
- **Focus on a plain load with all six ticked** (after round 2): "Rückblick abschließen", phone and desktop.
- **Round 2 probes:** a Cmd/Ctrl click on a row's link opens a second tab and leaves this tab's record without a trip;
  a lone "später" leaves the margin at "Noch kein Rückblick festgehalten."; phone rows 97 px (the card 196 px).
- **Focus on a plain load:** the active card; Tab 1 its hit, Tab 2 its primary (before round 1: 14 Tabs through the
  rail).
- **axe-core 4 (serious and critical):** `/review` fresh, and `/next` with the bar, desktop light and phone dark:
  **0** in all four.
- **Console:** no errors, except the expected `ERR_INTERNET_DISCONNECTED` of shot 16 (taken offline on purpose).

## Fixed after looking at the shots

- The tick rings had a blue square around them: the class `ring` is also a Tailwind utility (the old UI's build
  scans the source); renamed `tickring`.
- The done tally marks dropped 40 px below the tally: the done section's class `done` matched the marks' `done`
  state; the section is now `weekdone`.
- The bar's scoped `:global(...) .review-trail` rules compiled to the bare global selector, which hid the **whole
  dock** with Mehr open (and would have hidden the frame with the keyboard up); they now live in an unscoped block
  with full selectors.
- At 761–1180 px with a panel docked, the bar crushed its text: a container query drops the live count, then the
  long line.
- Phone: the active card started at the frame's edge (padding), an open step's title is allowed two lines (a done
  one stays on one under its strike), a done row hides its "abgehakt →" line, the ring sits centred on the title, the
  dock bar has 6 px above it.
- The fold's chevron was a mono glyph too small to see; it is a 14 px stroked chevron.

## Not shot

- "Finished, three days later": needs the server's day moved; held by `weeklyReview.test.js` (`restoreProgress`,
  `reviewPhase`).
- The phone with the on-screen keyboard and with the Inbox's clarify sheet: headless Chrome raises no keyboard and
  the phone Inbox opens as the Stapel; the hide rules are the same CSS as the Mehr case shot in `03b`.
- The motion itself (tick → hold → the card moves on, the ripple, the underline drawing): stills only.

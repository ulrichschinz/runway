/**
 * The weekly review as a guided checklist (plan M14, brief 0061; reworked in brief 0077), as pure
 * rules: the counts the snapshot gives in, the six steps out, and everything the Rückblick page and
 * its return bar decide — which step is "Jetzt dran", how far the review is, what the active card
 * offers, where the cursor goes, whether the page shows the checklist or the finished card, and
 * what a stored progress record is still worth.
 *
 * Two kinds of step. runway's own (`kind: 'auto'`, 1 Inbox and 4 Projekte) tick themselves while
 * their condition holds — the Inbox is empty, no active project is stuck — and can never be ticked
 * by hand; the person ticks the others (`kind: 'hand'`, 2, 3, 5, 6).
 *
 * The cursor only moves forward through the person's own actions (`cursorAfter`): a step that
 * opens again behind it (a capture lands in the Inbox) stays a plain open row until the cursor
 * wraps round to it, so nothing that happens during the review sends you back.
 *
 * Message keys only (`messages.review.de.js`), no `t()`: the page turns them into text.
 */
import { dayOf, plusDays } from './dates.js'
import { reviewDue } from './gtdRules.js'

/** How many of the week's done todos the page lists before "alle n in Alle zeigen". */
export const DONE_SHOWN = 7

/** The review's six steps. */
export const STEP_COUNT = 6

/** A step record older than this is a review nobody finished: it starts over. */
export const PROGRESS_TTL_MS = 7 * 864e5

/** A trip into a list older than this has been forgotten: the return bar goes. */
export const TRIP_TTL_MS = 3 * 36e5

const AUTO = new Set([1, 4])
const HAND = new Set([2, 3, 5, 6])

/**
 * The counts the steps show, from the store's lists.
 *
 * @param {{inbox: object[], next: object[], faellig: object[], followUpCounts: {due: number, soon: number},
 *   projects: Array<{name: string, status: string, stalled?: boolean}>, someday: object[]}} lists
 *   `projects` is the store's `projects` — the overview with the snapshot's reading of `stalled`
 *   (`withSnapshot`), so step 4 follows edits made on screen at once
 * @returns {{inbox: number, next: number, due: number, waitingDue: number, waitingSoon: number,
 *   stalled: string[], someday: number}}
 */
export function reviewCounts({ inbox, next, faellig, followUpCounts, projects, someday }) {
  return {
    inbox: inbox.length,
    next: next.length,
    due: faellig.length,
    waitingDue: followUpCounts?.due ?? 0,
    waitingSoon: followUpCounts?.soon ?? 0,
    stalled: projects.filter((p) => p.status === 'active' && p.stalled).map((p) => p.name),
    someday: someday.length,
  }
}

/**
 * @param {ReturnType<typeof reviewCounts>} counts
 * @param {Iterable<number>} [checked] the step ids the person ticked; ids of runway's steps are ignored
 * @returns {Array<{
 *   id: number, kind: 'auto'|'hand', what: string, why: {key: string, vars?: object},
 *   status: {key: string, vars?: object}, until?: {key: string, stay: string}, auto: boolean, ok: boolean,
 *   go: string|null, goLabel: string|null, short: string,
 * }>} `auto`: runway's condition holds now; `go`: the route of its list, or null
 */
export function reviewSteps(counts, checked = []) {
  const ticked = new Set(checked)
  const stalled = counts.stalled ?? []
  const step = (id, s) => {
    const kind = AUTO.has(id) ? 'auto' : 'hand'
    const auto = s.auto ?? false
    return {
      id, kind, what: `rs.${id}`, ...s, auto,
      ok: kind === 'auto' ? auto : ticked.has(id),
      goLabel: s.go ? `rs.${id}go` : null,
      short: `rs.${id}short`,
    }
  }
  return [
    step(1, {
      why: { key: 'rs.1w' },
      status: counts.inbox ? { key: 'rs.1s', vars: { n: counts.inbox } } : { key: 'rs.empty' },
      until: { key: 'rs.1until', stay: 'rs.1stay' },
      auto: counts.inbox === 0,
      go: '/inbox',
    }),
    step(2, { why: { key: 'rs.2w' }, status: { key: 'rs.2s', vars: { n: counts.next, d: counts.due } }, go: '/next' }),
    step(3, {
      why: { key: 'rs.3w' },
      status: { key: 'rs.3s', vars: { n: counts.waitingDue, s: counts.waitingDue + counts.waitingSoon } },
      go: '/waiting',
    }),
    step(4, {
      why: stalled.length ? { key: 'rs.4stalled', vars: { p: stalled.join(', ') } } : { key: 'rs.4w' },
      status: stalled.length ? { key: 'proj.stalledN', vars: { n: stalled.length } } : { key: 'proj.allMoving' },
      until: { key: 'rs.4until', stay: 'rs.4stay' },
      auto: stalled.length === 0,
      go: '/projects',
    }),
    step(5, { why: { key: 'rs.5w' }, status: { key: counts.someday === 1 ? 'rs.5s1' : 'rs.5s', vars: { n: counts.someday } }, go: '/someday' }),
    step(6, { why: { key: 'rs.6w' }, status: { key: 'rs.6s' }, go: null }),
  ]
}

/**
 * "Jetzt dran": the first open step at or after the cursor, else (wrapping round) the first open
 * step, else none.
 *
 * @param {Array<{id: number, ok: boolean}>} steps
 * @param {number|null} cursor  1..7, null for 1
 */
export function activeStep(steps, cursor) {
  const from = cursor ?? 1
  return steps.find((s) => !s.ok && s.id >= from) ?? steps.find((s) => !s.ok) ?? null
}

/**
 * How far the review is: the count of ticked steps (progress, never a step's position), the open
 * ones, the active one and each tally mark's state.
 *
 * @returns {{done: number, total: number, open: number, openIds: number[], active: number|null,
 *   allDone: boolean, marks: Array<{id: number, state: 'done'|'active'|'open'}>}}
 */
export function reviewProgress(steps, { cursor = null } = {}) {
  const active = activeStep(steps, cursor)?.id ?? null
  const openIds = steps.filter((s) => !s.ok).map((s) => s.id)
  return {
    done: steps.length - openIds.length,
    total: steps.length,
    open: openIds.length,
    openIds,
    active,
    allDone: openIds.length === 0,
    marks: steps.map((s) => ({ id: s.id, state: s.ok ? 'done' : s.id === active ? 'active' : 'open' })),
  }
}

/** The progress line: "4 von 6" (then "abgehakt"), or "Alle 6 abgehakt". */
export function progressLine(p) {
  return p.allDone ? { key: 'rs.progressAll', vars: { total: p.total } } : { key: 'rs.progress', vars: { n: p.done, total: p.total } }
}

/**
 * The finish area: primary once every step is ticked; otherwise the short names of the open steps
 * ("noch offen: Irgendwann, Kalender").
 */
export function finishLine(p) {
  return { primary: p.allDone, open: p.allDone ? [] : p.openIds.map((id) => `rs.${id}short`) }
}

/**
 * What the active card offers, primary first (brief 0077 §2.3): go into the list before a hand step
 * was visited, tick it after; runway's steps only go; "später" unless it is the only open step.
 *
 * @param {{id: number, kind: string, go: string|null, goLabel: string|null}} step
 * @param {{visited?: Iterable<number>, open: number}} ctx
 * @returns {Array<{do: 'go'|'tick'|'later', primary: boolean, key: string}>}
 */
export function cardActions(step, { visited = [], open }) {
  const go = { do: 'go', key: step.goLabel }
  const tick = { do: 'tick', key: 'rs.tick' }
  let main
  if (step.kind === 'auto') main = [go]
  else if (!step.go) main = [tick]
  else main = new Set(visited).has(step.id) ? [tick, go] : [go, tick]
  const out = main.map((a, i) => ({ ...a, primary: i === 0 }))
  if (open > 1) out.push({ do: 'later', primary: false, key: 'rs.later' })
  return out
}

/**
 * Where the cursor goes after an action: on past the step after ticking the active one, "später"
 * and a satisfied trip; onto it when the person picks it or starts a trip to it; nowhere otherwise
 * (ticking or unticking a collapsed row).
 *
 * @param {'tick'|'later'|'returnDone'|'activate'|'trip'|string} action
 */
export function cursorAfter(action, id, cursor) {
  if (action === 'tick' || action === 'later' || action === 'returnDone') return id + 1
  if (action === 'activate' || action === 'trip') return id
  return cursor
}

/**
 * The checklist has really begun: a hand step ticked or a list visited. A cursor moved by "später"
 * alone, or a fresh checklist from "Nochmal durchgehen", is not yet a review in progress (the margin
 * says "Rückblick läuft" only once it is).
 *
 * @param {object|null} record  a step record
 */
export const reviewStarted = (record) => !!(record?.checked?.length || record?.visited?.length)

/**
 * The checklist, or the finished card: right after finishing, while a finished record holds, and
 * all week after a review recorded anywhere — unless a new checklist was started since. `restarted`
 * ("Nochmal durchgehen" on this page, memory only) shows the checklist before anything is written,
 * so leaving it untouched brings the finished card back.
 */
export function reviewPhase({ due, status, justFinished, restarted = false }) {
  if (justFinished) return 'finished'
  if (restarted) return 'steps'
  if (status === 'finished' || (!due && status !== 'ok')) return 'finished'
  return 'steps'
}

/**
 * The finished card. A full review earns the filled coral ring and the underline under *sortiert*. A
 * partial one was recorded too, so its ring is coral as well, but drawn only (`partial`), and the
 * steps it left open are named. One recorded elsewhere (Claude, another device) has the filled ring
 * without the underline. "Nochmal durchgehen" waits until the stamp landed.
 *
 * @param {{status: string, record?: object, landed?: boolean}} restored  `restoreProgress`'s answer
 * @param {{reviewPending?: boolean}} [ctx]
 */
export function finishedView(restored, { reviewPending = false } = {}) {
  const f = restored?.status === 'finished' ? restored.record?.finished : null
  if (!f) return { full: false, open: [], ring: 'done', underline: false, canRestart: !reviewPending }
  const full = f.open.length === 0
  return {
    full,
    open: f.open.map((id) => `rs.${id}short`),
    ring: full ? 'done' : 'partial',
    underline: full,
    canRestart: !!restored.landed,
  }
}

/** The day the next weekly review is due (seven days on), or null. */
export const nextReviewDay = (day) => (day ? plusDays(day, 7) : null)

/** A fresh step record. */
export const emptyProgress = ({ since, now }) => ({
  v: 1, since: since ?? null, started: now, checked: [], visited: [], cursor: null, trip: null,
})

/** The record a finish leaves. */
export const finishedProgress = ({ day, at, open }) => ({ v: 1, finished: { day, at, open: [...open] } })

const ids = (list, allowed) => [...new Set((Array.isArray(list) ? list : []).filter((n) => Number.isInteger(n) && allowed(n)))]

/**
 * What a stored record is worth now (brief 0077 §6).
 *
 * @param {string|object|null|undefined} raw  the stored JSON (or the record itself)
 * @param {{since: string|null|undefined, ageDay: string|null, due: boolean, today: string|null,
 *   now: number, reviewPending?: boolean}} ctx  `since`: the summary's `last_review.weekly`,
 *   undefined while no summary is loaded; `ageDay`: that stamp's day
 * @returns {{status: 'unknown'|'none'|'stale'|'finished'|'ok', record?: object, landed?: boolean}}
 */
export function restoreProgress(raw, { since, ageDay, due, today, now, reviewPending = false }) {
  if (since === undefined) return { status: 'unknown' }
  if (raw == null) return { status: 'none' }
  let rec = raw
  if (typeof raw === 'string') {
    try {
      rec = JSON.parse(raw)
    } catch {
      return { status: 'stale' }
    }
  }
  if (!rec || typeof rec !== 'object' || rec.v !== 1) return { status: 'stale' }

  if (rec.finished) {
    const f = rec.finished
    if (typeof f !== 'object' || typeof f.day !== 'string') return { status: 'stale' }
    const record = finishedProgress({ day: f.day, at: f.at, open: ids(f.open, (n) => n >= 1 && n <= STEP_COUNT) })
    if (f.day === ageDay && !due) return { status: 'finished', record, landed: !reviewPending }
    if (f.day === today && f.day !== ageDay) return { status: 'finished', record, landed: false }
    return { status: 'stale' }
  }

  if ((rec.since ?? null) !== since) return { status: 'stale' }
  if (typeof rec.started !== 'number' || now - rec.started > PROGRESS_TTL_MS) return { status: 'stale' }
  const cursor = Number.isInteger(rec.cursor) && rec.cursor >= 1 && rec.cursor <= STEP_COUNT + 1 ? rec.cursor : null
  const t = rec.trip
  const trip = t && Number.isInteger(t.step) && t.step >= 1 && t.step <= 5 && typeof t.at === 'number' && now - t.at <= TRIP_TTL_MS
    ? { step: t.step, at: t.at }
    : null
  return {
    status: 'ok',
    record: {
      v: 1,
      since: rec.since ?? null,
      started: rec.started,
      checked: ids(rec.checked, (n) => HAND.has(n)),
      visited: ids(rec.visited, (n) => n >= 1 && n <= STEP_COUNT),
      cursor,
      trip,
    },
  }
}

/** Whether `path` is the step's list, or a page inside it (`/projects/Podcast`). */
export const onTarget = (path, go) => !!go && (path === go || path.startsWith(`${go}/`))

/**
 * The return bar in a list during the review's trip there, or null when there is no fresh trip.
 * Off the step's list it only leads back; on it, a hand step is ticked on the way back, and a
 * runway step satisfied during the trip leads back as done.
 *
 * @param {object|null} record  a step record (`restoreProgress(...).record`)
 * @param {ReturnType<typeof reviewSteps>} steps
 * @param {{now: number, path: string}} ctx
 */
export function trailFor(record, steps, { now, path }) {
  const trip = record?.trip
  if (!trip || now - trip.at > TRIP_TTL_MS) return null
  const step = steps.find((s) => s.id === trip.step)
  if (!step?.go) return null
  const target = onTarget(path, step.go)
  let action = 'back'
  if (target) {
    if (step.kind === 'hand' && !step.ok) action = 'tickBack'
    else if (step.kind === 'auto' && step.ok) action = 'backDone'
  }
  return {
    id: step.id,
    done: reviewProgress(steps).done,
    total: STEP_COUNT,
    what: step.what,
    short: step.short,
    status: step.status,
    kind: step.kind,
    ok: step.ok,
    target,
    action,
  }
}

/**
 * The margin's "Rückblick" (06 `todayPanel`): the server's day of the last weekly review and
 * the calendar days since, with `due` as `reviewDue` decides it. Only the Rückblick's page, bar
 * and margin panel read it, so it lives in these lazy rules, not in the entry's `gtdRules.js` (brief 0077).
 *
 * @param {string|null|undefined} lastWeekly  the last weekly review stamp (`/gtd/summary`)
 * @param {string} today  `YYYY-MM-DD`
 * @returns {{day: string|null, days: number|null, due: boolean}} `day` and `days` are null when
 *   no weekly review was ever recorded
 */
export function reviewAge(lastWeekly, today) {
  const day = lastWeekly ? dayOf(lastWeekly) : null
  const days = day ? Math.round((Date.parse(`${today}T12:00:00Z`) - Date.parse(`${day}T12:00:00Z`)) / 86400000) : null
  return { day, days, due: reviewDue(lastWeekly, today) }
}

/**
 * The page's eyebrow after "Rückblick" (06 `renderHead('review')`): the day of the last weekly
 * review and how long ago it was, or that none was ever recorded.
 *
 * @param {{day: string|null, days: number|null}|null} age  the store's `reviewAge`; null before the
 *   first snapshot
 * @returns {Array<{key: string, vars?: object}>} the parts, empty before the first snapshot
 */
export function reviewHead(age) {
  if (!age) return []
  if (!age.day) return [{ key: 'review.never' }]
  const ago = !age.days ? { key: 'review.today' } : age.days === 1 ? { key: 'review.ago1' } : { key: 'review.ago', vars: { n: age.days } }
  return [{ key: 'review.last', vars: { day: age.day } }, ago]
}

/**
 * How the margin's "Rückblick" (and only it) says how long ago the last weekly review was: ", heute." (0 days),
 * ", gestern." (1), ", vor {n} Tagen." (more). German has no "vor 1 Tagen".
 * It lives here, in the lazy review rules, not in `gtdRules.js`, which is entry code (brief 0077).
 *
 * @param {number} days  `reviewAge(…).days`
 * @returns {'m.reviewToday'|'m.reviewAgo1'|'m.reviewAgo'} the message key (`{n}` is the days)
 */
export function reviewAgoKey(days) {
  if (!days) return 'm.reviewToday'
  return days === 1 ? 'm.reviewAgo1' : 'm.reviewAgo'
}

/**
 * The week's done todos the page lists: the newest `n`, and how many more Alle holds.
 *
 * @param {object[]} doneWeek  newest first (the store's `doneWeek`)
 * @param {number} [n]
 * @returns {{rows: object[], more: number}}
 */
export function doneShown(doneWeek, n = DONE_SHOWN) {
  return { rows: doneWeek.slice(0, n), more: Math.max(0, doneWeek.length - n) }
}

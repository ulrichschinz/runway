import { describe, expect, it } from 'vitest'

import { withSnapshot } from '../src/shared/projectStalled.js'
import {
  DONE_SHOWN, PROGRESS_TTL_MS, TRIP_TTL_MS, activeStep, cardActions, cursorAfter, doneShown, emptyProgress,
  finishLine, finishedProgress, finishedView, nextReviewDay, onTarget, progressLine, restoreProgress, reviewAge, reviewAgoKey, reviewCounts,
  reviewHead, reviewPhase, reviewProgress, reviewStarted, reviewSteps, trailFor,
} from '../src/shared/weeklyReview.js'

// The counts the page reads from the snapshot (brief 0061).
const counts = (fields = {}) => ({
  inbox: 2, next: 9, due: 1, waitingDue: 1, waitingSoon: 2, stalled: [], someday: 4, ...fields,
})
const H = 36e5
const D = 864e5

describe('reviewCounts', () => {
  const list = (n) => Array.from({ length: n }, (_, i) => ({ uuid: `t${i}` }))

  it('counts the lists and passes the follow-ups through', () => {
    const c = reviewCounts({
      inbox: list(5), next: list(13), faellig: list(1), followUpCounts: { due: 2, soon: 3 }, projects: [], someday: list(3),
    })
    expect(c).toEqual({ inbox: 5, next: 13, due: 1, waitingDue: 2, waitingSoon: 3, stalled: [], someday: 3 })
  })

  it('names only the active projects that are stuck', () => {
    const projects = [
      { name: 'Podcast', status: 'active', stalled: true },
      { name: 'Garten', status: 'active', stalled: false },
      { name: 'Buch', status: 'on_hold', stalled: true },
    ]
    const c = reviewCounts({ inbox: [], next: [], faellig: [], followUpCounts: { due: 0, soon: 0 }, projects, someday: [] })
    expect(c.stalled).toEqual(['Podcast'])
  })
})

describe('step 4 follows the todos on screen (withSnapshot)', () => {
  const overview = [{ name: 'Podcast', status: 'active', explicit: true, counts: { pending: 1 } }]
  const step4 = (open) => reviewSteps(reviewCounts({
    inbox: [], next: [], faellig: [], followUpCounts: { due: 0, soon: 0 }, projects: withSnapshot(overview, open), someday: [],
  }))[3]
  const loose = { uuid: 'a', project: 'Podcast', tags: [], status: 'pending' }
  const nextAction = { uuid: 'b', project: 'Podcast', tags: ['next', '@büro'], status: 'pending' }

  it('opens while the project has no next action, ticks once one is added, opens again when it goes', () => {
    expect(step4([loose]).ok).toBe(false)
    expect(step4([loose, nextAction]).ok).toBe(true)
    expect(step4([loose]).ok).toBe(false)
  })
})

describe('reviewSteps', () => {
  it('walks 06’s six steps in order, each into its list (the calendar into none)', () => {
    const steps = reviewSteps(counts())
    expect(steps.map((s) => s.id)).toEqual([1, 2, 3, 4, 5, 6])
    expect(steps.map((s) => s.what)).toEqual(['rs.1', 'rs.2', 'rs.3', 'rs.4', 'rs.5', 'rs.6'])
    expect(steps.map((s) => s.go)).toEqual(['/inbox', '/next', '/waiting', '/projects', '/someday', null])
  })

  it('knows each step’s kind, its go label, its short name and runway’s condition', () => {
    const steps = reviewSteps(counts())
    expect(steps.map((s) => s.kind)).toEqual(['auto', 'hand', 'hand', 'auto', 'hand', 'hand'])
    expect(steps.map((s) => s.goLabel)).toEqual(['rs.1go', 'rs.2go', 'rs.3go', 'rs.4go', 'rs.5go', null])
    expect(steps.map((s) => s.short)).toEqual(['rs.1short', 'rs.2short', 'rs.3short', 'rs.4short', 'rs.5short', 'rs.6short'])
    expect(steps.map((s) => s.until?.key ?? null)).toEqual(['rs.1until', null, null, 'rs.4until', null, null])
    expect(steps.map((s) => s.until?.stay ?? null)).toEqual(['rs.1stay', null, null, 'rs.4stay', null, null])
  })

  it('gives each step its live count', () => {
    const [inbox, next, waiting, projects, someday, calendar] = reviewSteps(counts())
    expect(inbox.status).toEqual({ key: 'rs.1s', vars: { n: 2 } })
    expect(next.status).toEqual({ key: 'rs.2s', vars: { n: 9, d: 1 } })
    // "heute" are the follow-ups that have come; "diese Woche" counts them too
    expect(waiting.status).toEqual({ key: 'rs.3s', vars: { n: 1, s: 3 } })
    expect(projects.status).toEqual({ key: 'proj.allMoving' })
    expect(someday.status).toEqual({ key: 'rs.5s', vars: { n: 4 } })
    expect(reviewSteps(counts({ someday: 1 }))[4].status).toEqual({ key: 'rs.5s1', vars: { n: 1 } })
    expect(calendar.status).toEqual({ key: 'rs.6s' })
  })

  it('ticks itself where runway can check it: an empty Inbox, no stuck project', () => {
    const open = reviewSteps(counts({ stalled: ['Podcast'] }))
    expect(open.map((s) => s.ok)).toEqual([false, false, false, false, false, false])
    const clear = reviewSteps(counts({ inbox: 0 }))
    expect(clear.filter((s) => s.auto).map((s) => s.id)).toEqual([1, 4])
    expect(clear[0].ok).toBe(true)
    expect(clear[0].status).toEqual({ key: 'rs.empty' })
    expect(clear[3].ok).toBe(true)
  })

  it('ignores a hand tick on runway’s steps: only the condition ticks them', () => {
    const steps = reviewSteps(counts({ inbox: 3, stalled: ['Podcast'] }), [1, 2, 4, 6])
    expect(steps.filter((s) => s.ok).map((s) => s.id)).toEqual([2, 6])
    expect(reviewSteps(counts({ inbox: 0 }), [])[0].ok).toBe(true)
  })

  it('names the stuck projects in step 4', () => {
    const step = reviewSteps(counts({ stalled: ['Podcast', 'Garten'] }))[3]
    expect(step.why).toEqual({ key: 'rs.4stalled', vars: { p: 'Podcast, Garten' } })
    expect(step.status).toEqual({ key: 'proj.stalledN', vars: { n: 2 } })
    expect(reviewSteps(counts())[3].why).toEqual({ key: 'rs.4w' })
  })
})

describe('activeStep and reviewProgress', () => {
  const stalled = ['Podcast']

  it('starts at step 1 with everything open', () => {
    const p = reviewProgress(reviewSteps(counts({ stalled })))
    expect(p).toMatchObject({ done: 0, total: 6, open: 6, active: 1, allDone: false })
  })

  it('counts an empty Inbox as done before anything happens, and hands over step 2', () => {
    const p = reviewProgress(reviewSteps(counts({ inbox: 0, stalled })))
    expect(p).toMatchObject({ done: 1, active: 2 })
  })

  it('follows the cursor past open steps behind it', () => {
    const p = reviewProgress(reviewSteps(counts({ stalled })), { cursor: 3 })
    expect(p.active).toBe(3)
  })

  it('keeps the active step when one behind the cursor opens again', () => {
    const before = reviewProgress(reviewSteps(counts({ inbox: 0, stalled }), [2]), { cursor: 3 })
    expect(before).toMatchObject({ active: 3, done: 2 })
    const after = reviewProgress(reviewSteps(counts({ inbox: 2, stalled }), [2]), { cursor: 3 })
    expect(after.active).toBe(3)
    expect(after.openIds).toContain(1)
    expect(after.open).toBe(5)
  })

  it('wraps round to the first open step past the end', () => {
    expect(reviewProgress(reviewSteps(counts({ stalled }), [2, 3, 5, 6]), { cursor: 7 }).active).toBe(1)
  })

  it('goes on to the next open step when the cursor is on a done one', () => {
    expect(activeStep(reviewSteps(counts({ stalled }), [3]), 3).id).toBe(4)
  })

  it('has no active step once all six are done', () => {
    const p = reviewProgress(reviewSteps(counts({ inbox: 0 }), [2, 3, 5, 6]), { cursor: 4 })
    expect(p).toMatchObject({ done: 6, open: 0, openIds: [], active: null, allDone: true })
  })

  it('gives each tally mark its state', () => {
    const p = reviewProgress(reviewSteps(counts({ inbox: 0, stalled }), [2]), { cursor: 3 })
    expect(p.marks.map((m) => m.state)).toEqual(['done', 'done', 'active', 'open', 'open', 'open'])
  })
})

describe('cursorAfter', () => {
  it('moves past the step on a tick, "später" and a satisfied trip', () => {
    expect(cursorAfter('tick', 2, 2)).toBe(3)
    expect(cursorAfter('later', 3, 3)).toBe(4)
    expect(cursorAfter('returnDone', 1, 1)).toBe(2)
  })

  it('moves onto the step when it is picked or visited', () => {
    expect(cursorAfter('activate', 4, 2)).toBe(4)
    expect(cursorAfter('trip', 5, 2)).toBe(5)
  })

  it('stays for a collapsed row', () => {
    expect(cursorAfter('toggle', 5, 2)).toBe(2)
    expect(cursorAfter('untick', 5, null)).toBe(null)
  })

  it('"später" on the last open step wraps round to the first open one', () => {
    const steps = reviewSteps(counts({ stalled: ['Podcast'] }), [2, 3, 5])
    const cursor = cursorAfter('later', 6, 6)
    expect(activeStep(steps, cursor).id).toBe(1)
  })
})

describe('progressLine and finishLine', () => {
  it('says "n von 6" while steps are open, "Alle 6" when none is', () => {
    expect(progressLine(reviewProgress(reviewSteps(counts({ inbox: 0 }), [2, 3])))).toEqual({ key: 'rs.progress', vars: { n: 4, total: 6 } })
    expect(progressLine(reviewProgress(reviewSteps(counts({ inbox: 0 }), [2, 3, 5, 6])))).toEqual({ key: 'rs.progressAll', vars: { total: 6 } })
  })

  it('names the open steps, or makes the finish primary', () => {
    expect(finishLine(reviewProgress(reviewSteps(counts({ inbox: 0 }), [2, 3])))).toEqual({ primary: false, open: ['rs.5short', 'rs.6short'] })
    expect(finishLine(reviewProgress(reviewSteps(counts({ inbox: 0 }), [2, 3, 5, 6])))).toEqual({ primary: true, open: [] })
  })
})

describe('cardActions', () => {
  const [inbox, next, , , , calendar] = reviewSteps(counts())
  const keys = (a) => a.map((x) => `${x.do}${x.primary ? '!' : ''}:${x.key}`)

  it('goes first into a hand step’s list, then ticks it', () => {
    expect(keys(cardActions(next, { visited: [], open: 4 }))).toEqual(['go!:rs.2go', 'tick:rs.tick', 'later:rs.later'])
    expect(keys(cardActions(next, { visited: [2], open: 4 }))).toEqual(['tick!:rs.tick', 'go:rs.2go', 'later:rs.later'])
  })

  it('only ticks the calendar, only goes for a runway step', () => {
    expect(keys(cardActions(calendar, { visited: [], open: 2 }))).toEqual(['tick!:rs.tick', 'later:rs.later'])
    expect(keys(cardActions(inbox, { visited: [1], open: 2 }))).toEqual(['go!:rs.1go', 'later:rs.later'])
  })

  it('leaves "später" out when it is the only open step', () => {
    expect(keys(cardActions(calendar, { open: 1 }))).toEqual(['tick!:rs.tick'])
  })
})

describe('reviewPhase', () => {
  it('shows the finished card all week after a review', () => {
    expect(reviewPhase({ due: false, status: 'none', justFinished: false })).toBe('finished')
    expect(reviewPhase({ due: false, status: 'finished', justFinished: false })).toBe('finished')
  })

  it('shows the checklist once due, or after a restart', () => {
    expect(reviewPhase({ due: true, status: 'none', justFinished: false })).toBe('steps')
    expect(reviewPhase({ due: false, status: 'ok', justFinished: false })).toBe('steps')
  })

  it('a finish just made wins', () => {
    expect(reviewPhase({ due: true, status: 'ok', justFinished: true })).toBe('finished')
    expect(reviewPhase({ due: false, status: 'finished', justFinished: true, restarted: true })).toBe('finished')
  })

  it('"Nochmal durchgehen" shows the checklist before anything is written', () => {
    expect(reviewPhase({ due: false, status: 'finished', justFinished: false, restarted: true })).toBe('steps')
    expect(reviewPhase({ due: false, status: 'none', justFinished: false, restarted: true })).toBe('steps')
    // left untouched and come back: the finished card again
    expect(reviewPhase({ due: false, status: 'finished', justFinished: false, restarted: false })).toBe('finished')
  })
})

describe('reviewStarted', () => {
  it('is a tick or a visit, never a cursor alone', () => {
    expect(reviewStarted(null)).toBe(false)
    expect(reviewStarted(emptyProgress({ since: null, now: 1 }))).toBe(false)
    expect(reviewStarted({ ...emptyProgress({ since: null, now: 1 }), cursor: 3 })).toBe(false)
    expect(reviewStarted({ ...emptyProgress({ since: null, now: 1 }), checked: [2] })).toBe(true)
    expect(reviewStarted({ ...emptyProgress({ since: null, now: 1 }), visited: [1] })).toBe(true)
  })
})

describe('finishedView', () => {
  const fin = (open, landed = true) => ({ status: 'finished', record: finishedProgress({ day: '2026-12-04', at: 1, open }), landed })

  it('a full review earns the ring and the underline', () => {
    expect(finishedView(fin([]))).toEqual({ full: true, open: [], ring: 'done', underline: true, canRestart: true })
  })

  it('a partial one names what was left open, with a drawn (unfilled) coral ring and no underline', () => {
    expect(finishedView(fin([5, 6]))).toEqual({ full: false, open: ['rs.5short', 'rs.6short'], ring: 'partial', underline: false, canRestart: true })
  })

  it('offers no restart before the stamp landed', () => {
    expect(finishedView(fin([], false)).canRestart).toBe(false)
  })

  it('a review recorded elsewhere has the ring without the underline', () => {
    expect(finishedView({ status: 'none' })).toEqual({ full: false, open: [], ring: 'done', underline: false, canRestart: true })
    expect(finishedView({ status: 'none' }, { reviewPending: true }).canRestart).toBe(false)
  })
})

describe('nextReviewDay', () => {
  it('is a week on', () => {
    expect(nextReviewDay('2026-12-04')).toBe('2026-12-11')
    expect(nextReviewDay(null)).toBe(null)
  })
})

describe('restoreProgress', () => {
  const now = Date.parse('2026-12-04T10:00:00Z')
  const ctx = (fields = {}) => ({ since: '2026-11-17T09:00:00Z', ageDay: '2026-11-17', due: true, today: '2026-12-04', now, ...fields })
  const steps = (fields = {}) => JSON.stringify({ ...emptyProgress({ since: '2026-11-17T09:00:00Z', now: now - H }), ...fields })
  const fin = (day, open = []) => JSON.stringify(finishedProgress({ day, at: now, open }))

  it('knows nothing before the summary', () => {
    expect(restoreProgress(steps(), ctx({ since: undefined }))).toEqual({ status: 'unknown' })
  })

  it('has nothing without a record, and drops what it cannot read', () => {
    expect(restoreProgress(null, ctx()).status).toBe('none')
    expect(restoreProgress('{nope', ctx()).status).toBe('stale')
    expect(restoreProgress(JSON.stringify({ v: 2 }), ctx()).status).toBe('stale')
  })

  it('drops a checklist begun before a review recorded elsewhere', () => {
    expect(restoreProgress(steps(), ctx({ since: '2026-12-01T08:00:00Z' })).status).toBe('stale')
    const never = JSON.stringify(emptyProgress({ since: null, now }))
    expect(restoreProgress(never, ctx({ since: null })).status).toBe('ok')
  })

  it('keeps a checklist a few days, not more than a week', () => {
    expect(restoreProgress(steps({ started: now - 8 * D }), ctx()).status).toBe('stale')
    expect(restoreProgress(steps({ started: now - 4 * D }), ctx()).status).toBe('ok')
  })

  it('cleans the lists', () => {
    const r = restoreProgress(steps({ checked: [2, 2, 1, '3', 5], visited: [1, 9, 2], cursor: 9 }), ctx())
    expect(r.record).toMatchObject({ checked: [2, 5], visited: [1, 2], cursor: null })
  })

  it('forgets an old trip and a trip to the calendar, and keeps the record', () => {
    const old = restoreProgress(steps({ trip: { step: 2, at: now - 4 * H }, checked: [2] }), ctx())
    expect(old.status).toBe('ok')
    expect(old.record.trip).toBe(null)
    expect(old.record.checked).toEqual([2])
    expect(restoreProgress(steps({ trip: { step: 6, at: now } }), ctx()).record.trip).toBe(null)
    expect(restoreProgress(steps({ trip: { step: 2, at: now - H } }), ctx()).record.trip).toEqual({ step: 2, at: now - H })
  })

  it('holds a finish all week once its stamp landed', () => {
    const r = restoreProgress(fin('2026-12-04'), ctx({ ageDay: '2026-12-04', due: false }))
    expect(r).toMatchObject({ status: 'finished', landed: true })
    const later = restoreProgress(fin('2026-12-01'), ctx({ ageDay: '2026-12-01', due: false }))
    expect(later).toMatchObject({ status: 'finished', landed: true })
  })

  it('drops a finish once the review is due again', () => {
    expect(restoreProgress(fin('2026-11-27'), ctx({ ageDay: '2026-11-27', due: true })).status).toBe('stale')
  })

  it('keeps a finish of today the stamp has not reached, without a restart', () => {
    expect(restoreProgress(fin('2026-12-04'), ctx())).toMatchObject({ status: 'finished', landed: false })
  })

  it('keeps a restart closed while the new finish waits, though an earlier stamp is of today', () => {
    const r = restoreProgress(fin('2026-12-04'), ctx({ ageDay: '2026-12-04', due: false, reviewPending: true }))
    expect(r).toMatchObject({ status: 'finished', landed: false })
  })

  it('drops a finish of an earlier day the stamp does not carry', () => {
    expect(restoreProgress(fin('2026-12-02'), ctx({ ageDay: '2026-11-17', due: true })).status).toBe('stale')
  })
})

describe('onTarget', () => {
  it('matches the list and the pages inside it', () => {
    expect(onTarget('/projects', '/projects')).toBe(true)
    expect(onTarget('/projects/Podcast', '/projects')).toBe(true)
    expect(onTarget('/nextx', '/next')).toBe(false)
    expect(onTarget('/someday', '/next')).toBe(false)
    expect(onTarget('/next', null)).toBe(false)
  })
})

describe('trailFor', () => {
  const now = Date.parse('2026-12-04T10:00:00Z')
  const rec = (trip, checked = []) => ({ ...emptyProgress({ since: null, now }), checked, trip })
  const stalled = ['Podcast']

  it('shows nothing without a fresh trip', () => {
    const steps = reviewSteps(counts({ stalled }))
    expect(trailFor(null, steps, { now, path: '/next' })).toBe(null)
    expect(trailFor(rec(null), steps, { now, path: '/next' })).toBe(null)
    expect(trailFor(rec({ step: 2, at: now - 4 * H }), steps, { now, path: '/next' })).toBe(null)
    expect(trailFor(rec({ step: 2, at: now - 2 * H }), steps, { now, path: '/next' })).not.toBe(null)
  })

  it('ticks a hand step on the way back, only from its own list', () => {
    const steps = reviewSteps(counts({ stalled }))
    expect(trailFor(rec({ step: 2, at: now }), steps, { now, path: '/next' })).toMatchObject({ id: 2, action: 'tickBack', target: true })
    expect(trailFor(rec({ step: 2, at: now }), steps, { now, path: '/someday' })).toMatchObject({ action: 'back', target: false })
    const ticked = reviewSteps(counts({ stalled }), [2])
    expect(trailFor(rec({ step: 2, at: now }, [2]), ticked, { now, path: '/next' }).action).toBe('back')
  })

  it('leads back from a runway step, as done once its condition holds', () => {
    const open = reviewSteps(counts({ stalled }))
    expect(trailFor(rec({ step: 4, at: now }), open, { now, path: '/projects/Podcast' }).action).toBe('back')
    const fixed = reviewSteps(counts({ stalled: [] }))
    expect(trailFor(rec({ step: 4, at: now }), fixed, { now, path: '/projects/Podcast' }).action).toBe('backDone')
  })

  it('counts progress as the page does', () => {
    const steps = reviewSteps(counts({ inbox: 0, stalled }), [2, 3])
    const trail = trailFor(rec({ step: 5, at: now }, [2, 3]), steps, { now, path: '/someday' })
    expect(trail).toMatchObject({ done: 3, total: 6, what: 'rs.5', short: 'rs.5short', kind: 'hand', ok: false })
    expect(trail.done).toBe(reviewProgress(steps).done)
  })
})

describe('TTL constants', () => {
  it('a week for the checklist, three hours for a trip', () => {
    expect(PROGRESS_TTL_MS).toBe(7 * D)
    expect(TRIP_TTL_MS).toBe(3 * H)
  })
})

describe('reviewHead', () => {
  it('says nothing before the first snapshot', () => {
    expect(reviewHead(null)).toEqual([])
  })

  it('says that no review was ever recorded', () => {
    expect(reviewHead({ day: null, days: null, due: true })).toEqual([{ key: 'review.never' }])
  })

  it('names the day and how long ago it was', () => {
    expect(reviewHead({ day: '2026-11-03', days: 8, due: true })).toEqual([
      { key: 'review.last', vars: { day: '2026-11-03' } }, { key: 'review.ago', vars: { n: 8 } },
    ])
    expect(reviewHead({ day: '2026-11-10', days: 1, due: false })[1]).toEqual({ key: 'review.ago1' })
    expect(reviewHead({ day: '2026-11-11', days: 0, due: false })[1]).toEqual({ key: 'review.today' })
  })
})

describe('doneShown', () => {
  const done = (n) => Array.from({ length: n }, (_, i) => ({ uuid: `d${i}` }))

  it('lists the newest few and counts the rest', () => {
    expect(doneShown(done(DONE_SHOWN + 3))).toEqual({ rows: done(DONE_SHOWN), more: 3 })
    expect(doneShown(done(2))).toEqual({ rows: done(2), more: 0 })
    expect(doneShown([])).toEqual({ rows: [], more: 0 })
  })
})

describe('reviewAgoKey', () => {
  it('says heute, gestern (one day ago, not "vor 1 Tagen"), then vor n Tagen', () => {
    expect(reviewAgoKey(0)).toBe('m.reviewToday')
    expect(reviewAge('20261109T100000Z', '2026-11-10').days).toBe(1)
    expect(reviewAgoKey(1)).toBe('m.reviewAgo1')
    expect(reviewAgoKey(2)).toBe('m.reviewAgo')
    expect(reviewAgoKey(7)).toBe('m.reviewAgo')
  })
})

describe('reviewAge', () => {
  it('has no day without a recorded weekly review, and is due', () => {
    expect(reviewAge(null, '2026-11-10')).toEqual({ day: null, days: null, due: true })
  })
  it('counts calendar days in server time, today as 0', () => {
    expect(reviewAge('20261110T080000Z', '2026-11-10')).toEqual({ day: '2026-11-10', days: 0, due: false })
    // 23:30 UTC on 9 Nov is 00:30 on 10 Nov in Berlin
    expect(reviewAge('20261109T233000Z', '2026-11-10').days).toBe(0)
    expect(reviewAge('20261104T100000Z', '2026-11-10')).toEqual({ day: '2026-11-04', days: 6, due: false })
  })
  it('crosses a DST night by whole days and is due from seven on', () => {
    // 25 Oct 2026 is the night the clocks go back
    expect(reviewAge('20261024T100000Z', '2026-10-31')).toEqual({ day: '2026-10-24', days: 7, due: true })
  })
})

import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { KEY, accountOf, forAccount, readKey, removeKey, writeKey } from '../shared/browserStorage.js'
import {
  cursorAfter, emptyProgress, finishedProgress, restoreProgress, reviewAge, reviewCounts, reviewSteps,
} from '../shared/weeklyReview.js'
import { useGtdStore } from './stores/gtd.js'

/**
 * Where the weekly review stands (brief 0077): which hand steps are ticked, which lists the review
 * visited, the cursor ("Jetzt dran"), the trip into a list the return bar leads back from — or, once
 * finished, the finish and what it left open. Kept per account in `review:{account}`
 * (`browserStorage.js`, class DRAFT: removed on logout, kept locked on a 401), so a reload in the
 * middle of the review, or of the week after it, loses nothing.
 *
 * Reached only from the Rückblick page and its return bar (`review/ReviewTrail.vue`), both lazy, so
 * none of it weighs on the entry. The rules are pure (`shared/weeklyReview.js`); this module holds
 * the state and writes it.
 *
 * Nothing is written by looking: the first mutation creates the record. A record is deleted only by
 * `load()`, and only against a loaded summary (`restoreProgress` → `stale`). No cross-tab sync: the
 * last writer wins, and the record is read again on every mount of the page or the bar.
 */

/**
 * The signed-in account's key (`review:{account}`), or null while no account is bound: memory only.
 * Resolved here rather than in `browserStorage.js`, which is entry code (brief 0077's budget).
 */
const reviewKey = () => forAccount(KEY.review, accountOf())

/** The stored record as last read or written (a step record or a finished one), or null. */
export const record = ref(null)
/**
 * The day `finish()` ran (memory only): the finished card that day, whatever the stamp says yet.
 * Read as "just finished" only while it is still today (`justFinishedOf`), and cleared by a restart
 * or a stale record, so a tab left open into the next week does not hold the card.
 */
export const justFinished = ref(null)
export const justFinishedOf = (gtd) => !!justFinished.value && justFinished.value === gtd.today
/**
 * "Nochmal durchgehen" was pressed on this page (memory only): the checklist shows, but nothing is
 * written until the first step is ticked, visited or put off. Cleared on the next mount of the page,
 * so an untouched restart gives the finished card back.
 */
export const restarted = ref(false)
/** How the person came back from a trip: `{id, kind: 'ticked'|'back'|'auto'}`, for the page's motion. */
export const arrival = ref(null)
/** The Rückblick's "Erledigt · letzte 7 Tage" is open (memory only). */
export const reviewDoneOpen = ref(false)

/** The summary's last weekly review stamp; undefined while no summary is loaded. */
export function lastReviewAt(gtd) {
  if (!gtd.summary) return undefined
  return gtd.summary.last_review?.weekly ?? null
}

/** The last weekly review's day, the days since and whether one is due; null before the summary. */
export const reviewAgeOf = (gtd) => (gtd.today ? reviewAge(gtd.summary?.last_review?.weekly, gtd.today) : null)

/** A weekly review is waiting in the outbox, in any state. */
export const reviewPendingOf = (gtd) => gtd.ops.some((op) => op.kind === 'review')

/** `restoreProgress` against the store now: reactive on the summary, the outbox and the record. */
export function restoredOf(gtd, now = Date.now()) {
  const age = reviewAgeOf(gtd)
  return restoreProgress(record.value, {
    since: lastReviewAt(gtd),
    ageDay: age?.day ?? null,
    due: age?.due ?? true,
    today: gtd.today,
    now,
    reviewPending: reviewPendingOf(gtd),
  })
}

/** The step record in force, or null. */
function stepRecordOf(gtd) {
  const r = restoredOf(gtd)
  return r.status === 'ok' ? r.record : null
}

/**
 * The six steps, the single place that builds them, so the page and the bar never disagree. Step 4
 * reads `gtd.projects` — the overview with the snapshot's `stalled` (`withSnapshot`) — so a next
 * action added on a project page ticks it at once.
 */
export function reviewStepsOf(gtd, rec = stepRecordOf(gtd)) {
  return reviewSteps(reviewCounts({
    inbox: gtd.inbox,
    next: gtd.next,
    faellig: gtd.sectionsFor().faellig,
    followUpCounts: gtd.followUpCounts,
    projects: gtd.projects,
    someday: gtd.someday,
  }), rec?.checked ?? [])
}

/** Read the record again; drop it when it is worth nothing any more (the only delete). */
export function load(gtd = useGtdStore(), now = Date.now()) {
  if (!gtd.loaded) return
  const raw = readKey(reviewKey())
  let parsed = null
  if (raw) {
    try {
      parsed = JSON.parse(raw)
    } catch {
      parsed = raw
    }
  }
  // storage refused (undefined): keep what memory holds
  if (raw !== undefined) record.value = parsed
  const r = restoredOf(gtd, now)
  if (r.status === 'stale') {
    record.value = null
    justFinished.value = null
    removeKey(reviewKey())
  } else if (r.status === 'ok' || r.status === 'finished') {
    record.value = r.record
  }
}

function save(next) {
  record.value = next
  const key = reviewKey()
  if (key) writeKey(key, JSON.stringify(next))
}

/** The step record to change: the one in force, or a fresh one. */
function editable(gtd, now) {
  const rec = stepRecordOf(gtd)
  return rec ? { ...rec } : emptyProgress({ since: lastReviewAt(gtd), now })
}

function mutate(fn, now = Date.now()) {
  const gtd = useGtdStore()
  if (!gtd.loaded) return null
  const rec = editable(gtd, now)
  fn(rec, now)
  save(rec)
  return rec
}

const without = (list, id) => list.filter((x) => x !== id)

/** Tick a hand step; `active`: it was "Jetzt dran", so the cursor moves past it. */
export const tick = (id, { active = false } = {}) => mutate((r) => {
  r.checked = [...without(r.checked, id), id]
  if (active) r.cursor = cursorAfter('tick', id, r.cursor)
})

export const untick = (id) => mutate((r) => {
  r.checked = without(r.checked, id)
})

export const later = (id) => mutate((r) => {
  r.cursor = cursorAfter('later', id, r.cursor)
})

export const activate = (id) => mutate((r) => {
  r.cursor = cursorAfter('activate', id, r.cursor)
})

/** Leave for a step's list: the bar there leads back. */
export const startTrip = (id) => mutate((r, now) => {
  r.trip = { step: id, at: now }
  r.visited = [...without(r.visited, id), id]
  r.cursor = cursorAfter('trip', id, r.cursor)
})

/** End the trip, if there is one; writes nothing otherwise. */
export function endTrip() {
  const gtd = useGtdStore()
  if (!gtd.loaded || !stepRecordOf(gtd)?.trip) return
  mutate((r) => {
    r.trip = null
  })
}

/** Back from a runway step that got satisfied on the way: on past it. */
export const returnDone = (id) => mutate((r) => {
  r.trip = null
  r.cursor = cursorAfter('returnDone', id, r.cursor)
})

/** The trip in force, or null (for the page's arrival). */
export const tripOf = (gtd) => stepRecordOf(gtd)?.trip ?? null

/**
 * "Rückblick abschließen": the finished record replaces the steps, the review goes to the outbox.
 * @param {number[]} openIds  the steps left open
 */
export function finish(openIds, now = Date.now()) {
  const gtd = useGtdStore()
  if (!gtd.loaded) return
  save(finishedProgress({ day: gtd.today, at: now, open: openIds }))
  justFinished.value = gtd.today
  restarted.value = false
  gtd.recordReview()
}

/**
 * "Nochmal durchgehen": a fresh checklist against the stamp now in force. The finished record stays
 * stored until the first step mutation replaces it with a fresh step record (`editable`), so a
 * restart pressed by mistake and left alone costs nothing.
 */
export function restart() {
  const gtd = useGtdStore()
  if (!gtd.loaded) return
  restarted.value = true
  justFinished.value = null
}

/**
 * A coarse clock (once a minute) for a component's life, so a trip older than three hours drops
 * its bar on its own, also in a tab left open overnight.
 */
export function useCoarseNow() {
  const now = ref(Date.now())
  let clock = 0
  onMounted(() => {
    clock = setInterval(() => {
      now.value = Date.now()
    }, 60_000)
  })
  onBeforeUnmount(() => clearInterval(clock))
  return now
}

/** Reactive views for a component. */
export function useReviewProgress() {
  const gtd = useGtdStore()
  const restored = computed(() => restoredOf(gtd))
  const stepRecord = computed(() => (restored.value.status === 'ok' ? restored.value.record : null))
  const steps = computed(() => (gtd.loaded ? reviewStepsOf(gtd, stepRecord.value) : []))
  const age = computed(() => reviewAgeOf(gtd))
  return { gtd, age, restored, stepRecord, steps, reviewPending: computed(() => reviewPendingOf(gtd)) }
}

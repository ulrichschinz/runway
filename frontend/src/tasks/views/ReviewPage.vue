<script setup>
/**
 * Rückblick, geführt (plan M14, brief 0061; reworked in brief 0077): the weekly review as a guided
 * checklist that always hands you the next thing to do.
 *
 * Six steps with real tick rings (24 px, larger than a todo's on purpose: Uli's "abhaken"). runway
 * ticks its own two (Inbox empty, no stuck project) and keeps them live; the person ticks the rest.
 * One step is "Jetzt dran": an expanded card with its actions — into the list, "✓ Abhaken",
 * "später". The cursor only moves forward on the person's own actions (`cursorAfter`), so a capture
 * during the review never takes the card back. A tally of six ink strokes repeats "4 von 6
 * abgehakt" — the only "x von y" on this screen (the margin's Heute drops its lens here).
 *
 * Leaving through a step's way into its list starts a trip; the list shows a return bar
 * (`review/ReviewTrail.vue`), and any way back here ends it (`g r`, Enter ticks what you reviewed).
 * "Rückblick abschließen" records the review (`POST /gtd/review`, through the outbox), stays allowed
 * with steps open and names them; the page then holds the finished card all week — a full review
 * with the coral underline under *sortiert*, a partial one with what it left open.
 *
 * This departs from 06's "01 ✓" step (`06-kombination/web.css` `.step`) on purpose: that look had no
 * visible tick control. Progress lives in `review:{account}` (`tasks/reviewProgress.js`).
 */
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import NoticeBar from '../../layout/NoticeBar.vue'
import AppFrame from '../../layout/AppFrame.vue'
import EyebrowLine from '../../layout/ui/EyebrowLine.vue'
import PageHeading from '../../layout/ui/PageHeading.vue'
import PillButton from '../../layout/ui/PillButton.vue'
import SectionRule from '../../layout/ui/SectionRule.vue'
import { useFrame } from '../../composables/useFrame.js'
import { addMessages, t } from '../../shared/i18n.js'
import reviewMessages from '../../shared/messages.review.de.js'
import {
  cardActions, doneShown, finishLine, finishedView, nextReviewDay, progressLine, reviewHead, reviewPhase, reviewProgress,
} from '../../shared/weeklyReview.js'
import InkStrike from '../components/InkStrike.vue'
import { showDone } from '../listState.js'
import { notice, showNotice, undoNotice } from '../notice.js'
import {
  activate, arrival, endTrip, finish, justFinishedOf, later, load, restart, restarted, reviewDoneOpen, startTrip, tick, tripOf,
  untick, useReviewProgress,
} from '../reviewProgress.js'

// The page's own texts travel in its chunk (brief 0061); in before anything renders.
addMessages(reviewMessages)

const frame = useFrame()
const router = useRouter()
const { gtd, age, restored, stepRecord, steps, reviewPending } = useReviewProgress()

// Motion (brief 0077 §4.3), the tokens' durations: the ring and check (fast) and the ink (strike,
// from 120 ms) settle, a hold, then the card moves on (slow).
const HOLD_MS = 500
const SLOW_MS = 260
const RIPPLE_MS = 300
const reduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, reduced() ? 0 : ms))

const text = (part) => t(part.key, part.vars)
const eyebrow = computed(() => [t('nav.review'), ...reviewHead(age.value).map(text)])

// ── the checklist ─────────────────────────────────────────────────────────────────────
const cursor = computed(() => stepRecord.value?.cursor ?? null)
const visited = computed(() => stepRecord.value?.visited ?? [])
const progress = computed(() => reviewProgress(steps.value, { cursor: cursor.value }))
/** The card stays on a step while its tick settles (or an arrival plays), then moves on. */
const override = ref(null)
/** Ticked steps shown open for a moment, so their ink draws on arrival. */
const holding = ref(new Set())
const activeId = computed(() => override.value ?? progress.value.active)

const live = computed(() => {
  const rows = steps.value.map((s) => {
    const ok = s.ok && !holding.value.has(s.id)
    const active = s.id === activeId.value
    return {
      ...s,
      shownOk: ok,
      active,
      label: t(s.what),
      whyText: text(s.why),
      statusText: text(s.status),
      tagText: s.kind === 'auto' ? (ok ? t('rs.autoDone') : `${t('rs.byRunway')} · ${t(s.until.key)}`) : '',
      // a held card whose step is ticked offers nothing more: only its ink plays out
      actions: active && !ok ? cardActions(s, { visited: visited.value, open: progress.value.open }) : [],
      stayText: s.kind === 'auto' && !ok && active && visited.value.includes(s.id) ? t(s.until.stay) : '',
    }
  })
  const done = rows.filter((r) => r.shownOk).length
  const p = { ...progress.value, done, allDone: done === rows.length, openIds: rows.filter((r) => !r.shownOk).map((r) => r.id) }
  return {
    rows,
    marks: rows.map((r) => ({ id: r.id, state: r.shownOk ? 'done' : r.active ? 'active' : 'open' })),
    done,
    line: progressLine(p),
    allDone: p.allDone,
    finish: finishLine(p),
  }
})
/** While the finish plays, the checklist as it was when the button was pressed. */
const frozen = ref(null)
const view = computed(() => frozen.value ?? live.value)
const finishNames = computed(() => view.value.finish.open.map((k) => t(k)).join(', '))

// ── the phases ────────────────────────────────────────────────────────────────────────
const phase = computed(() => reviewPhase({
  due: age.value?.due ?? true, status: restored.value.status, justFinished: justFinishedOf(gtd), restarted: restarted.value,
}))
const shownPhase = computed(() => (frozen.value ? 'steps' : phase.value))
const finished = computed(() => finishedView(restored.value, { reviewPending: reviewPending.value }))
const nextDay = computed(() => nextReviewDay(restored.value.record?.finished?.day ?? age.value?.day ?? null))
const sealed = computed(() => gtd.loaded && shownPhase.value === 'finished' && finished.value.underline)
// the finished card's ring and lines read the finished record; a restart shows steps over it
const sealing = ref(false)
const leaving = ref(false)
const rippling = ref(false)
const neverReviewed = computed(() => age.value && !age.value.day && !(stepRecord.value?.checked?.length))

// ── the live region and the focus ───────────────────────────────────────────────────
const said = ref('')
async function say(message) {
  said.value = ''
  await nextTick()
  said.value = message
}
const nowSaid = () => {
  const a = live.value.rows.find((r) => r.id === progress.value.active)
  return a ? t('rs.saidNow', { what: a.label }) : t('rs.saidAll')
}

const root = ref(null)
async function focusNext() {
  await nextTick()
  const el = root.value?.querySelector('.step.active [data-primary]') ?? root.value?.querySelector('[data-finish]')
  el?.focus()
}

/**
 * A click on runway's own step while it is already "Jetzt dran": it cannot be ticked by hand, so
 * its ring turns once and its line "prüft runway · hakt sich ab, sobald …" lights up — the answer
 * is on screen, not only in the live region.
 */
const nudged = ref(null)
let nudgeTimer = 0
function nudge(r) {
  nudged.value = null
  clearTimeout(nudgeTimer)
  requestAnimationFrame(() => {
    nudged.value = r.id
    nudgeTimer = setTimeout(() => {
      nudged.value = null
    }, 1200)
  })
  say(`${r.label}: ${r.tagText}.`)
}

let advancing = false
let alive = true
onBeforeUnmount(() => {
  alive = false
  clearTimeout(nudgeTimer)
})

/** The active step is ticked: ring, check and ink settle, the card moves on, the focus follows. */
async function advanceTick(s) {
  if (advancing) return
  advancing = true
  override.value = s.id
  tick(s.id, { active: true })
  await wait(HOLD_MS)
  override.value = null
  say(`${t('rs.saidDone', { what: t(s.what) })} ${nowSaid()}`)
  await wait(SLOW_MS)
  advancing = false
  if (alive) focusNext()
}

async function onHit(r) {
  if (advancing) return
  if (r.kind === 'auto') {
    if (r.ok) {
      say(t('rs.saidAuto', { what: r.label }))
      return
    }
    if (r.active) {
      nudge(r)
      return
    }
    activate(r.id)
    say(nowSaid())
    await wait(SLOW_MS)
    focusNext()
    return
  }
  if (r.ok) {
    untick(r.id)
    say(t('rs.saidOpen', { what: r.label }))
  } else if (r.active) {
    advanceTick(r)
  } else {
    tick(r.id)
    say(t('rs.saidDone', { what: r.label }))
  }
}

async function onAction(r, a) {
  if (advancing) return
  if (a.do === 'go') goInto(r)
  else if (a.do === 'tick') advanceTick(r)
  else {
    later(r.id)
    say(`${t('rs.saidLater', { what: r.label })} ${nowSaid()}`)
    await wait(SLOW_MS)
    focusNext()
  }
}

/**
 * A row's way into its list: the trip starts only for a plain click in this tab. A Cmd/Ctrl/Shift
 * or middle click opens another tab (RouterLink's own guard), and this one stays on the Rückblick.
 */
function onGo(event, r) {
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0 || event.defaultPrevented) return
  startTrip(r.id)
}

/** Into a step's list: the trip starts, its list shows the way back. */
function goInto(r) {
  startTrip(r.id)
  router.push(r.go)
}

/** ↑ ↓ between the steps' ticks. */
function onListKey(event) {
  if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
  const hits = [...(root.value?.querySelectorAll('.hit') ?? [])]
  const i = hits.indexOf(document.activeElement)
  if (i < 0) return
  event.preventDefault()
  hits[Math.max(0, Math.min(hits.length - 1, i + (event.key === 'ArrowDown' ? 1 : -1)))]?.focus()
}

// ── arriving from a list ─────────────────────────────────────────────────────────────
async function arrive() {
  restarted.value = false
  load(gtd)
  const trip = tripOf(gtd)
  if (trip) {
    endTrip()
    if (!arrival.value) arrival.value = { id: trip.step, kind: 'back' }
  }
  const a = arrival.value
  arrival.value = null
  if (shownPhase.value !== 'steps') return
  if (!a) {
    // a plain way here (no trip): the router leaves the focus alone, but where nothing holds it (a
    // fresh load, `g r`) it starts at the card, so one Tab reaches its tick and the next its action
    await nextTick()
    const held = document.activeElement
    // all six ticked: no card, so the one thing left, the finish
    if (!held || held === document.body) {
      (root.value?.querySelector('.step.active') ?? root.value?.querySelector('[data-finish]'))?.focus({ preventScroll: true })
    }
    return
  }
  const s = steps.value.find((x) => x.id === a.id)
  if (a.kind === 'back') {
    focusNext()
    return
  }
  advancing = true
  override.value = a.id
  if (a.kind === 'ticked' && !reduced()) {
    holding.value = new Set([a.id])
    await nextTick()
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
    holding.value = new Set()
    await wait(HOLD_MS)
  } else {
    holding.value = new Set()
    await nextTick()
    await wait(120)
  }
  override.value = null
  if (s) say(`${t('rs.saidDone', { what: t(s.what) })} ${nowSaid()}`)
  await wait(SLOW_MS)
  advancing = false
  if (alive) focusNext()
}
const stopArrive = watch(() => gtd.loaded, (loaded) => {
  if (!loaded) return
  arrive()
  queueMicrotask(() => stopArrive())
}, { immediate: true })

// ── finishing ────────────────────────────────────────────────────────────────────────
const finishedText = ref(null)
async function onFinish() {
  if (advancing) return
  advancing = true
  const open = live.value.rows.filter((r) => !r.shownOk).map((r) => r.id)
  frozen.value = live.value
  finish(open)
  showNotice(t('notice.review'))
  if (!reduced()) {
    rippling.value = true
    await wait(RIPPLE_MS)
    leaving.value = true
    await wait(SLOW_MS)
  }
  sealing.value = open.length === 0 && !reduced()
  frozen.value = null
  rippling.value = false
  leaving.value = false
  advancing = false
  await nextTick()
  finishedText.value?.focus()
}

async function again() {
  restart()
  sealing.value = false
  await nextTick()
  focusNext()
}

// ── the week's done ──────────────────────────────────────────────────────────────────
const done = computed(() => doneShown(gtd.doneWeek))

/** Alle with its done section on: the whole week, where every row can be opened. */
function showAllDone() {
  showDone.value = true
  router.push('/all')
}
</script>

<template>
  <AppFrame v-bind="frame.props.value" v-on="frame.on">
    <template #head>
      <div class="text" :class="{ sealed, sealing: sealed && sealing }">
        <EyebrowLine :parts="eyebrow" />
        <PageHeading :parts="t('h.review')" />
        <div
          v-if="gtd.loaded && shownPhase === 'steps'" class="progress" :class="{ leaving }" data-fold
          role="progressbar" :aria-label="t('rs.progressLabel')" aria-valuemin="0" :aria-valuemax="view.rows.length"
          :aria-valuenow="view.done" :aria-valuetext="t('rs.progressValue', { n: view.done, total: view.rows.length })"
        >
          <p class="count" aria-hidden="true">
            <template v-if="view.allDone">{{ text(view.line) }}</template>
            <template v-else><span class="n">{{ text(view.line) }}</span> <span class="unit">{{ t('rs.progressDone') }}</span></template>
          </p>
          <div class="tally" aria-hidden="true">
            <span v-for="m in view.marks" :key="m.id" class="mark" :class="m.state"><InkStrike :seed="'review-seg-' + m.id" /></span>
          </div>
        </div>
        <p v-if="gtd.loaded && shownPhase === 'steps' && neverReviewed" class="first" :class="{ leaving }" data-fold>{{ t('rs.first') }}</p>
      </div>
    </template>

    <div v-if="gtd.loaded" ref="root" class="review">
      <p class="sr" aria-live="polite">{{ said }}</p>

      <template v-if="shownPhase === 'steps'">
        <div class="checklist" :class="{ leaving, rippling }">
          <ol class="steps" :aria-label="t('rs.steps')" @keydown="onListKey">
            <li
              v-for="(r, i) in view.rows" :key="r.id" class="step"
              :class="[r.kind, { ok: r.shownOk, active: r.active, nudged: nudged === r.id }]" :style="{ '--i': i }" :aria-current="r.active ? 'step' : undefined"
              :tabindex="r.active ? -1 : undefined"
            >
              <Transition name="fold">
                <div v-if="r.active" class="eye fold"><div class="in"><EyebrowLine :parts="[t('rs.now')]" /></div></div>
              </Transition>
              <button
                type="button" class="hit" role="checkbox" :aria-checked="r.shownOk ? 'true' : 'false'"
                :aria-readonly="r.kind === 'auto' ? 'true' : undefined" :aria-labelledby="`rs-what-${r.id}`"
                :aria-describedby="[!r.shownOk && `rs-why-${r.id}`, r.kind === 'auto' && `rs-tag-${r.id}`, r.stayText && `rs-stay-${r.id}`].filter(Boolean).join(' ') || undefined"
                @click="onHit(r)"
              >
                <span class="tickring" aria-hidden="true">
                  <span class="disc"><svg viewBox="0 0 24 24" class="check"><path pathLength="1" d="M7 12.5l3.2 3.2L17 9" /></svg></span>
                </span>
                <span class="body">
                  <span :id="`rs-what-${r.id}`" class="what"><span class="ink"><span class="txt">{{ r.label }}</span><InkStrike :seed="'review-' + r.id" /></span></span>
                  <span v-if="!r.shownOk" :id="`rs-why-${r.id}`" class="why">{{ r.whyText }}</span>
                  <span v-if="r.kind === 'auto'" :id="`rs-tag-${r.id}`" class="tag">{{ r.tagText }}</span>
                  <span v-if="r.stayText" :id="`rs-stay-${r.id}`" class="stay">{{ r.stayText }}</span>
                </span>
              </button>
              <span v-if="r.active" class="go plain">{{ r.go ? r.statusText : t('rs.6short') }}</span>
              <RouterLink
                v-else-if="r.go" :to="r.go" class="go" :class="{ muted: r.shownOk }"
                :aria-label="t('rs.goTo', { what: r.label, status: r.shownOk && r.kind === 'hand' ? t('rs.ticked') : r.statusText })"
                @click="onGo($event, r)"
              >
                {{ r.shownOk && r.kind === 'hand' ? t('rs.ticked') : r.statusText }} <span class="arrow" aria-hidden="true">→</span>
              </RouterLink>
              <span v-else class="go fixedgo">{{ t('rs.6short') }}</span>
              <Transition name="fold">
                <div v-if="r.active && r.actions.length" class="act fold">
                  <div class="in actions">
                    <template v-for="a in r.actions" :key="a.do">
                      <button v-if="a.do === 'later'" type="button" class="later" @click="onAction(r, a)">{{ t(a.key) }}</button>
                      <PillButton
                        v-else :action="a.primary" :class="['act-' + a.do, { primary: a.primary }]" :data-primary="a.primary || undefined"
                        @click="onAction(r, a)"
                      >
                        <span v-if="a.do === 'tick'" aria-hidden="true">✓</span>{{ t(a.key) }}<span v-if="a.do === 'go'" aria-hidden="true">→</span>
                      </PillButton>
                    </template>
                  </div>
                </div>
              </Transition>
            </li>
          </ol>

          <div class="finish" :class="{ ready: view.finish.primary }">
            <p v-if="view.finish.primary" class="ready-line">{{ t('rs.finishReady') }}</p>
            <div class="finish-row">
              <PillButton :action="view.finish.primary" :quiet="!view.finish.primary" class="finish-btn" data-finish @click="onFinish">
                {{ t('rs.finish') }}
              </PillButton>
              <span class="hint">
                {{ view.finish.primary ? t('rs.finishHint') : t('rs.finishOpen', { names: finishNames }) }}
              </span>
            </div>
          </div>
        </div>
      </template>

      <Transition v-else name="rise" appear>
        <section class="finished" :class="{ partial: finished.ring === 'partial' }">
          <span class="tickring big" aria-hidden="true">
            <span class="disc"><svg viewBox="0 0 24 24" class="check"><path pathLength="1" d="M7 12.5l3.2 3.2L17 9" /></svg></span>
          </span>
          <div class="ftext">
            <p ref="finishedText" class="fhead" tabindex="-1">{{ t('rs.finished') }}</p>
            <p v-if="finished.open.length" class="fopen">{{ t('rs.leftOpen', { names: finished.open.map((k) => t(k)).join(', ') }) }}</p>
            <p v-if="nextDay" class="fnext">{{ t('rs.nextOn', { day: nextDay }) }}</p>
            <PillButton v-if="finished.canRestart" class="again" @click="again">
              {{ t('rs.again') }}
            </PillButton>
          </div>
        </section>
      </Transition>

      <section class="weekdone" :aria-label="t('rs.done')">
        <template v-if="gtd.doneWeek.length">
          <button
            type="button" class="doneToggle" :aria-expanded="reviewDoneOpen ? 'true' : 'false'" aria-controls="rs-done-rows"
            :aria-label="t('rs.doneToggle')" @click="reviewDoneOpen = !reviewDoneOpen"
          >
            <span aria-hidden="true" class="dt-label"><SectionRule :parts="[t('rs.done'), t('rs.doneWhen'), gtd.doneWeek.length]" /></span>
            <svg class="chev" viewBox="0 0 12 12" aria-hidden="true"><path d="M4.5 2.5 8 6l-3.5 3.5" /></svg>
          </button>
          <div v-show="reviewDoneOpen" id="rs-done-rows">
            <ul class="rows">
              <li v-for="d in done.rows" :key="d.uuid" class="row">
                <span class="dtxt"><span class="dink">{{ d.description }}<InkStrike :seed="d.uuid" /></span></span>
                <span v-if="d.project" class="meta">{{ d.project }}</span>
              </li>
            </ul>
            <button type="button" class="more" @click="showAllDone">
              {{ done.more ? t('rs.doneMore', { n: done.more }) : t('rs.doneAll') }} <span aria-hidden="true">→</span>
            </button>
          </div>
        </template>
        <p v-else class="none">{{ t('rs.doneNone') }}</p>
      </section>
    </div>
    <template #notice>
      <NoticeBar v-if="notice" :key="notice.id" :text="notice.text" :undo="!!notice.undo" :ms="notice.ms" @undo="undoNotice" />
    </template>
    <template #margin><component :is="frame.margin" :view="frame.props.value.view" /></template>
  </AppFrame>
</template>

<style scoped>
.text { display: grid; row-gap: 12px; }

/* ── progress: "4 von 6 abgehakt" and the tally of six ink strokes ── */
.progress { margin-top: 6px; transition: opacity var(--rw-dur-slow) var(--rw-ease); }
.progress.leaving { opacity: 0; }
.count { margin: 0; display: flex; align-items: baseline; gap: 6px; font-size: 22px; font-weight: 500; line-height: 1.2; color: var(--rw-text); }
.count .unit { font-size: 15.5px; font-weight: 400; color: var(--rw-mute); }
.tally { display: flex; gap: 8px; max-width: 360px; margin-top: 10px; }
.mark { flex: 1; position: relative; height: 12px; }
/* each stroke stays inside its own mark, so six read as six (a tally), never one line */
.mark :deep(.strike) { left: 1px; width: calc(100% - 2px); }
.mark::before {
  content: ''; position: absolute; left: 0; right: 0; top: 50%; height: 1px; margin-top: -0.5px; border-radius: 1px;
  background: var(--rw-rule-strong);
  transition: opacity var(--rw-dur-fast), height var(--rw-dur-slow) var(--rw-ease), margin var(--rw-dur-slow) var(--rw-ease), background var(--rw-dur-slow);
}
.mark.active::before { height: 2px; margin-top: -1px; background: var(--rw-text); }
.mark.done::before { opacity: 0; transition-delay: 120ms; }
.mark :deep(.strike path) { transition: stroke-dashoffset var(--rw-dur-fast) var(--rw-ease), opacity 0s var(--rw-dur-fast); }
.mark.done :deep(.strike path) {
  opacity: 1; stroke-dashoffset: 0; transition: stroke-dashoffset var(--rw-dur-strike) var(--rw-ease) 120ms, opacity 0s 120ms;
}
.first { margin: -2px 0 0; font-size: 13.5px; color: var(--rw-mute); transition: opacity var(--rw-dur-slow) var(--rw-ease); }
.first.leaving { opacity: 0; }

/* ── the coral underline under "sortiert": a full review, all week ── */
.sealed :deep(h1 em) { position: relative; }
.sealed :deep(h1 em)::after {
  content: ''; position: absolute; left: 0; right: 0.04em; bottom: -0.08em; height: 0.2em; background: var(--rw-action);
  -webkit-mask: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 10' preserveAspectRatio='none'><path d='M1.5 6.6 C 22 4.2, 48 7.4, 70 5.2 S 92 4.4, 98.5 3.6' stroke='black' stroke-width='3.6' stroke-linecap='round' fill='none'/></svg>") center / 100% 100% no-repeat;
  mask: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 10' preserveAspectRatio='none'><path d='M1.5 6.6 C 22 4.2, 48 7.4, 70 5.2 S 92 4.4, 98.5 3.6' stroke='black' stroke-width='3.6' stroke-linecap='round' fill='none'/></svg>") center / 100% 100% no-repeat;
}
.sealing :deep(h1 em)::after { animation: seal var(--rw-dur-settle) var(--rw-ease) both; }
@keyframes seal {
  from { clip-path: inset(0 100% 0 0); }
  to { clip-path: inset(0 0 0 0); }
}

/* ── the steps ── */
.checklist { transition: opacity var(--rw-dur-slow) var(--rw-ease); }
.checklist.leaving { opacity: 0; }
.steps { list-style: none; margin: 16px 0 0; padding: 0; }
.step {
  position: relative; display: grid; grid-template-columns: 44px minmax(0, 1fr) auto; column-gap: 14px; align-items: center;
  grid-template-areas: '. eye eye' 'hit hit go' '. act act';
  min-height: 60px; padding: 8px 4px; border-bottom: 1px solid var(--rw-rule); border-radius: 0;
  transition: background var(--rw-dur-slow) var(--rw-ease), border-color var(--rw-dur-slow), padding var(--rw-dur-slow) var(--rw-ease), margin var(--rw-dur-slow) var(--rw-ease);
}
/* the marker rule of "Jetzt dran": its own element, a clean straight line in the rounded card */
.step::before {
  content: ''; position: absolute; left: 0; top: 14px; bottom: 14px; width: 2px; border-radius: 1px;
  background: var(--rw-marker); transform: scaleY(0); transform-origin: center;
  transition: transform var(--rw-dur-slow) var(--rw-ease);
}
.step.active {
  background: var(--rw-surface); border-radius: var(--rw-radius-lg); border-bottom-color: transparent;
  padding: 16px 16px 18px 4px; margin: 6px 0;
}
.step.active::before { transform: scaleY(1); }
.step:focus { outline: none; }

.hit {
  grid-area: hit; display: grid; grid-template-columns: 44px minmax(0, 1fr); column-gap: 14px; align-items: center;
  min-width: 0; min-height: 44px; padding: 0; text-align: left; color: inherit; border-radius: var(--rw-radius-md);
  transition: background var(--rw-dur-fast);
}
/* touch keeps :hover after a tap: only a real pointer gets the fills */
@media (hover: hover) {
  .hand .hit:hover { background: var(--rw-hover); }
  .hand .hit:hover .disc { box-shadow: inset 0 0 0 1.5px var(--rw-text); }
  .go:hover, .later:hover { background: var(--rw-hover); }
  .later:hover { color: var(--rw-text); }
  .doneToggle:hover .chev { stroke: var(--rw-text); }
  .doneToggle:hover :deep(.eyebrow) { color: var(--rw-text); }
  .more:hover { color: var(--rw-text); }
}
.auto.ok .hit, .auto.active .hit { cursor: default; }
/* runway's step, clicked while it is the card: the dashed ring turns once, its line lights up */
.nudged .disc { animation: watch var(--rw-dur-settle) var(--rw-ease); }
@keyframes watch {
  from { transform: rotate(0deg); }
  to { transform: rotate(90deg); }
}
.tag { width: fit-content; max-width: 100%; border-radius: var(--rw-radius-sm); transition: color var(--rw-dur-fast), background var(--rw-dur-fast), box-shadow var(--rw-dur-fast); }
.nudged .tag { color: var(--rw-text); background: var(--rw-hover); box-shadow: 0 0 0 3px var(--rw-hover); }
.tickring { width: 44px; height: 44px; display: grid; place-items: center; }
.disc {
  width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center;
  box-shadow: inset 0 0 0 1.5px var(--rw-mute);
  transition: box-shadow var(--rw-dur-fast), background var(--rw-dur-fast) var(--rw-ease), transform var(--rw-dur-fast) var(--rw-ease);
}
.auto:not(.ok) .disc { box-shadow: none; border: 1.5px dashed var(--rw-mute); }
.ok .disc, .finished:not(.partial) .disc { background: var(--rw-action); box-shadow: inset 0 0 0 1.5px var(--rw-action); border: 0; transform: scale(0.88); }
.check { width: 24px; height: 24px; overflow: visible; }
.check path {
  fill: none; stroke: var(--rw-on-action); stroke-width: 2; stroke-linecap: round; stroke-linejoin: round;
  stroke-dasharray: 1; stroke-dashoffset: 1; transition: stroke-dashoffset var(--rw-dur-fast) var(--rw-ease);
}
.ok .check path, .finished:not(.partial) .check path { stroke-dashoffset: 0; transition-delay: 60ms; }

.body { display: block; min-width: 0; padding: 2px 0; }
.what { display: block; font-size: 16px; font-weight: 500; line-height: 1.35; color: var(--rw-text); }
.active .what { font-size: 17px; }
.ink { position: relative; display: inline-block; max-width: 100%; vertical-align: top; }
.txt { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; transition: color var(--rw-dur-strike) 120ms; }
.ok .txt { color: var(--rw-mute); }
.ink :deep(.strike path) { transition: stroke-dashoffset var(--rw-dur-fast) var(--rw-ease), opacity 0s var(--rw-dur-fast); }
.ok .ink :deep(.strike path) {
  opacity: 1; stroke-dashoffset: 0; transition: stroke-dashoffset var(--rw-dur-strike) var(--rw-ease) 120ms, opacity 0s 120ms;
}
.why { display: block; margin-top: 2px; font-size: 13px; color: var(--rw-mute); }
.tag { display: block; margin-top: 4px; font-family: var(--rw-font-mono); font-size: 11px; color: var(--rw-mute); }
/* a runway step visited and still open: why it will not tick, and that finishing is still yours */
.stay { display: block; margin-top: 6px; font-size: 12.5px; line-height: 1.4; color: var(--rw-mute); }

.go {
  grid-area: go; display: inline-flex; align-items: center; gap: 6px; min-height: 44px; padding: 0 12px; border-radius: var(--rw-radius-pill);
  font-size: 13.5px; font-weight: 500; white-space: nowrap; color: var(--rw-text); text-decoration: none;
}
.go.muted { color: var(--rw-mute); font-weight: 400; }
.go.muted .arrow { opacity: 0.5; }
.go.fixedgo, .go.plain { font-family: var(--rw-font-mono); font-size: 11.5px; font-weight: 400; color: var(--rw-mute); }
.go.fixedgo:hover, .go.plain:hover { background: transparent; }

/* the card's eyebrow and actions open and close (0fr ↔ 1fr) */
.eye { grid-area: eye; }
.act { grid-area: act; }
.fold { display: grid; grid-template-rows: 1fr; }
.fold > .in { min-height: 0; overflow: hidden; padding: 4px; margin: -4px; }
.eye .in { padding-bottom: 6px; }
.fold-enter-active, .fold-leave-active {
  transition: grid-template-rows var(--rw-dur-slow) var(--rw-ease), opacity var(--rw-dur-slow) var(--rw-ease);
}
.fold-enter-from, .fold-leave-to { grid-template-rows: 0fr; opacity: 0; }
.actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-top: 14px; }
.actions .pill { gap: 8px; }
.later {
  min-height: 44px; padding: 0 10px; border-radius: var(--rw-radius-pill);
  font-family: var(--rw-font-mono); font-size: 11.5px; color: var(--rw-mute);
}

/* the finish: a ripple over the ticked rings, then the checklist steps aside */
.rippling .ok .disc { animation: ripple var(--rw-dur-base) var(--rw-ease) calc(var(--i) * 50ms) both; }
@keyframes ripple {
  0% { transform: scale(0.88); }
  50% { transform: scale(1.08); }
  100% { transform: scale(0.88); }
}

.finish { margin: 18px 0 8px; }
.ready-line { margin: 0 0 12px; font-size: 15.5px; color: var(--rw-text); }
.finish-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; }
.finish:not(.ready) .finish-btn { border-color: var(--rw-rule-strong); color: var(--rw-text); padding: 0 18px; }
.hint { font-family: var(--rw-font-mono); font-size: 11.5px; color: var(--rw-mute); }

/* ── the finished card ── */
.finished { display: grid; grid-template-columns: 44px minmax(0, 1fr); column-gap: 14px; padding: 8px 4px 0; }
.finished .tickring { align-self: start; }
.finished .disc { width: 28px; height: 28px; }
/* a partial review was recorded too: the coral ring and check, drawn, not filled */
.finished.partial .disc { background: transparent; box-shadow: inset 0 0 0 1.5px var(--rw-action); transform: scale(0.88); }
.finished.partial .check path { stroke: var(--rw-action); stroke-dashoffset: 0; }
.fhead { margin: 9px 0 0; font-size: 17px; font-weight: 500; color: var(--rw-text); outline: none; }
.fopen, .fnext { margin: 4px 0 0; font-size: 13.5px; color: var(--rw-mute); }
.again { margin-top: 14px; }
.rise-enter-active { transition: opacity var(--rw-dur-slow) var(--rw-ease), transform var(--rw-dur-slow) var(--rw-ease); }
.rise-enter-from { opacity: 0; transform: translateY(6px); }

/* ── the week's done, folded away ── */
.weekdone { margin-top: 40px; }
.doneToggle { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 44px; padding: 0 4px 0 0; color: inherit; text-align: left; }
.dt-label { flex: 1; min-width: 0; }
.dt-label :deep(.sec) { margin: 0; }
.chev { flex: none; width: 14px; height: 14px; fill: none; stroke: var(--rw-mute); stroke-width: 1.5; stroke-linecap: round; stroke-linejoin: round; transition: transform var(--rw-dur-fast) var(--rw-ease); }
.doneToggle[aria-expanded='true'] .chev { transform: rotate(90deg); }
.none { margin: 12px 4px 0; color: var(--rw-mute); font-size: 14px; }
/* 06 base.css .donelist: struck through, at rest */
.rows { list-style: none; margin: 8px 0 0; padding: 0 4px; display: grid; gap: 7px; }
.row { display: flex; gap: 10px; align-items: baseline; min-width: 0; }
.dtxt { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--rw-mute); font-size: 13.5px; }
.dink { position: relative; }
.dink :deep(.strike path) { opacity: 1; stroke-dashoffset: 0; }
.meta { margin-left: auto; font-family: var(--rw-font-mono); font-size: 11px; color: var(--rw-mute); white-space: nowrap; }
.more {
  display: inline-flex; align-items: center; gap: 6px; min-height: 44px; margin-top: 4px; padding: 0 4px;
  font-family: var(--rw-font-mono); font-size: 11.5px; color: var(--rw-mute);
}

@media (prefers-reduced-motion: reduce) {
  .review *, .review *::before, .review *::after, .tally *, .tally *::before, .mark :deep(path), .ink :deep(path) { transition-delay: 0s !important; }
  .nudged .disc { animation: none; }
}

@media (max-width: 760px) {
  .text { row-gap: 8px; }
  .count { font-size: 20px; }
  .tally { max-width: none; gap: 6px; }
  .mark :deep(.strike) { left: 3px; width: calc(100% - 6px); }
  .step {
    grid-template-columns: 44px minmax(0, 1fr); column-gap: 8px; min-height: 60px;
    grid-template-areas: '. eye' 'hit hit' '. go' '. act';
  }
  .hit { column-gap: 8px; }
  /* an open step's title may take two lines; a done one stays on one, under its strike */
  .step:not(.ok) .txt { white-space: normal; }
  /* the count link keeps its 44 px target but takes only ~32 px of the row */
  .step .go { justify-self: start; padding: 0; min-height: 44px; margin: -8px 0 -4px; }
  /* the dashed ring already says "runway's": the long tag only on the card */
  .step.auto:not(.active) .tag { display: none; }
  .step.active .go { min-height: 0; padding: 2px 0 6px; }
  /* a done row stays one calm line on the phone: its list is a tab away */
  .step.ok .go { display: none; }
  .step.ok { min-height: 56px; }
  .step.active { padding: 14px 12px 16px 4px; }
  /* the primary takes the whole line only when a secondary follows it; alone, "später" stays at its right */
  .actions .primary { flex: 1 1 auto; min-height: 48px; }
  .actions:has(.act-tick:not(.primary), .act-go:not(.primary)) .primary { flex-basis: 100%; }
  .actions .act-tick:not(.primary), .actions .act-go:not(.primary) { flex: 1; }
  .actions .later { margin-left: auto; }
  .finish.ready .finish-btn { flex: 1 1 100%; min-height: 48px; }
  .finished .disc { width: 36px; height: 36px; }
  .finished .check { width: 30px; height: 30px; }
  .fhead { margin-top: 12px; }
  .meta { display: none; }
}
</style>

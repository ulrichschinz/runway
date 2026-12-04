<script setup>
/**
 * The way back to the Rückblick from a list (brief 0077 §5): while the weekly review visits a step's
 * list (a trip, started on the Rückblick page), the list shows a band with the review's progress, the
 * step and one action — "✓ Abhaken & zurück" for a hand step on its own list, "Zurück zum
 * Rückblick" otherwise, and a coral "Zurück zum Rückblick →" once runway's own step got satisfied
 * during the trip (a next action added to Podcast). × ends the trip and keeps you here.
 *
 * Placed by `AppFrame`'s `trail` slot: the bottom of the page column on wide screens (after the
 * notice and the capture line, so neither moves it), in the phone dock under the notice. Every
 * ListFrame page and Projekte put it there as an async component, so this file, its texts and the
 * progress module stay out of the entry. A trip older than three hours shows nothing (a coarse
 * clock, once a minute).
 *
 * The keyboard's way back is the existing `g r`: mounting the Rückblick ends the trip, and the
 * focus lands on "✓ Abhaken" there.
 */
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import PillButton from '../../layout/ui/PillButton.vue'
import { addMessages, t } from '../../shared/i18n.js'
import reviewMessages from '../../shared/messages.review.de.js'
import { trailFor } from '../../shared/weeklyReview.js'
import InkStrike from '../components/InkStrike.vue'
import { arrival, endTrip, load, returnDone, tick, useCoarseNow, useReviewProgress } from '../reviewProgress.js'

addMessages(reviewMessages)

const route = useRoute()
const router = useRouter()
const { gtd, stepRecord, steps } = useReviewProgress()

const now = useCoarseNow()

watch(() => gtd.loaded, (loaded) => {
  if (loaded) load(gtd)
}, { immediate: true })

const trail = computed(() => (gtd.loaded ? trailFor(stepRecord.value, steps.value, { now: now.value, path: route.path }) : null))
const text = (part) => t(part.key, part.vars)
const status = computed(() => {
  const tr = trail.value
  if (!tr || tr.kind !== 'auto') return ''
  return tr.ok ? t('rs.autoDone') : text(tr.status)
})

function act() {
  const tr = trail.value
  if (!tr) return
  if (tr.action === 'tickBack') {
    tick(tr.id, { active: true })
    endTrip()
    arrival.value = { id: tr.id, kind: 'ticked' }
  } else if (tr.action === 'backDone') {
    returnDone(tr.id)
    arrival.value = { id: tr.id, kind: 'auto' }
  } else {
    endTrip()
    arrival.value = { id: tr.id, kind: 'back' }
  }
  router.push('/review')
}
</script>

<template>
  <Transition name="trail" appear>
    <aside v-if="trail" class="review-trail" :class="[trail.kind, { ok: trail.ok }]" :aria-label="t('rt.region')">
      <span class="tickring" aria-hidden="true">
        <span class="disc"><svg viewBox="0 0 24 24" class="check"><path pathLength="1" d="M7 12.5l3.2 3.2L17 9" /></svg></span>
      </span>
      <span class="words">
        <span class="wide-only">
          <span class="step">{{ t('rt.step', { n: trail.done, total: trail.total }) }}</span>
          <span class="what"><span class="ink"><span class="txt">{{ t(trail.what) }}</span><InkStrike :seed="'review-' + trail.id" /></span></span>
        </span>
        <!-- phone and a crushed column: the step's short name, then the progress spelled as such
             ("2/6 abgehakt"), so it never reads as a position next to a list's own "1 von 5" -->
        <span class="phone-only">
          <span class="pcount">{{ t('rt.stepPhone', { n: trail.done, total: trail.total }) }}</span>
          <span class="pname">{{ t(trail.short) }}</span>
        </span>
      </span>
      <span class="end">
        <span v-if="status" class="status" aria-live="polite">{{ status }}</span>
        <PillButton :action="trail.action !== 'back'" class="go" @click="act">
          <template v-if="trail.action === 'tickBack'"><span aria-hidden="true">✓</span>{{ t('rt.tickBack') }}</template>
          <template v-else>{{ t('rt.back') }}<span v-if="trail.action === 'backDone'" aria-hidden="true">→</span></template>
        </PillButton>
      </span>
      <button type="button" class="close" :aria-label="t('rt.close')" @click="endTrip"><span aria-hidden="true">×</span></button>
    </aside>
  </Transition>
</template>

<style scoped>
.review-trail {
  position: relative; flex: none; display: grid; grid-template-columns: 44px minmax(0, 1fr) auto 44px; align-items: center;
  height: 56px; max-width: 760px; margin: 8px 48px 12px; padding: 0 8px 0 6px;
  background: var(--rw-surface); border: 1px solid var(--rw-rule-strong); border-radius: var(--rw-radius-lg);
  box-shadow: var(--ar-shadow-md); color: var(--rw-text); container: trail / inline-size;
}
/* the "Jetzt dran" card's marker rule, drawn as its own line */
.review-trail::before {
  content: ''; position: absolute; left: 0; top: 12px; bottom: 12px; width: 2px; border-radius: 1px; background: var(--rw-marker);
}

.tickring { width: 44px; height: 44px; display: grid; place-items: center; }
.disc {
  width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center;
  box-shadow: inset 0 0 0 1.5px var(--rw-mute);
  transition: box-shadow var(--rw-dur-fast), background var(--rw-dur-base) var(--rw-ease), transform var(--rw-dur-base) var(--rw-ease);
}
.auto:not(.ok) .disc { box-shadow: none; border: 1.5px dashed var(--rw-mute); }
.ok .disc { background: var(--rw-action); box-shadow: inset 0 0 0 1.5px var(--rw-action); transform: scale(0.88); }
.check { width: 24px; height: 24px; overflow: visible; }
.check path {
  fill: none; stroke: var(--rw-on-action); stroke-width: 2; stroke-linecap: round; stroke-linejoin: round;
  stroke-dasharray: 1; stroke-dashoffset: 1; transition: stroke-dashoffset var(--rw-dur-fast) var(--rw-ease) 60ms;
}
.ok .check path { stroke-dashoffset: 0; }

.words { min-width: 0; padding: 0 12px 0 4px; }
.wide-only { display: grid; min-width: 0; }
.phone-only { display: none; }
.step { font-family: var(--rw-font-mono); font-size: 11px; line-height: 1.4; color: var(--rw-mute); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.what { display: block; min-width: 0; font-size: 14.5px; font-weight: 500; line-height: 1.35; }
.ink { position: relative; display: inline-block; max-width: 100%; vertical-align: top; }
.txt { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; transition: color var(--rw-dur-strike); }
.hand.ok .txt { color: var(--rw-mute); }
.hand.ok .ink :deep(.strike path) { opacity: 1; stroke-dashoffset: 0; }

.end { display: flex; align-items: center; gap: 12px; }
.status { font-family: var(--rw-font-mono); font-size: 12px; color: var(--rw-mute); white-space: nowrap; }
.go { gap: 8px; }
.close {
  width: 44px; height: 44px; display: grid; place-items: center; border-radius: 50%;
  font-size: 20px; line-height: 1; color: var(--rw-mute);
}
@media (hover: hover) {
  .close:hover { color: var(--rw-text); background: var(--rw-hover); }
}

/* a narrow page column (761–1180 px with a panel docked): the live count goes first, then the long line */
@container trail (max-width: 560px) {
  .status { display: none; }
}
@container trail (max-width: 440px) {
  .wide-only { display: none; }
  .phone-only { display: grid; }
}
.pcount, .pname { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pcount { font-family: var(--rw-font-mono); font-size: 10.5px; line-height: 1.35; color: var(--rw-mute); }
.pname { font-size: 13.5px; font-weight: 500; line-height: 1.3; }

.trail-enter-active { transition: opacity var(--rw-dur-slow) var(--rw-ease), transform var(--rw-dur-slow) var(--rw-ease); }
.trail-leave-active { transition: opacity var(--rw-dur-fast); }
.trail-enter-from { opacity: 0; transform: translateY(8px); }
.trail-leave-to { opacity: 0; }

@media (max-width: 760px) {
  .review-trail { height: 48px; margin: 6px 10px 6px; padding: 0 2px 0 0; grid-template-columns: 40px minmax(0, 1fr) auto 40px; }
  .tickring { width: 40px; }
  .words { padding: 0 8px 0 2px; }
  .wide-only { display: none; }
  .phone-only { display: grid; min-width: 0; }
  .status { display: none; }
  .go { padding: 0 14px; margin: -2px 0; }
  .close { width: 40px; height: 44px; margin: -2px 0; }
}
</style>

<style>
/* Rules that read the frame around the bar (unscoped: they match AppFrame's and PhoneDock's own
   classes; `.review-trail` is this component's alone). */
.frame.docked .review-trail { margin-left: 32px; margin-right: 32px; }
@media (max-width: 760px) {
  /* out of the way while the keyboard is up, a sheet is open or the Mehr sheet is */
  .frame.kbd .review-trail,
  .frame:has(> .sheet) .review-trail,
  .dock:has([data-more][aria-expanded='true']) .review-trail { display: none; }
}
</style>

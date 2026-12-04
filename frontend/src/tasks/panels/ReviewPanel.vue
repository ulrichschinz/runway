<script setup>
/**
 * "Rückblick" in the margin column (plan M12; 06 `todayPanel`): the day of the last weekly review
 * and how long ago it was ("Zuletzt Di 03.11., vor 7 Tagen.", "…, gestern.", "…, heute."); once it is due (seven days, or
 * never recorded: the rail's yellow ring, `reviewDue`) a way to begin it, with its keys `g` `r`.
 *
 * While a review runs (a step record with a tick or a visited list, brief 0077) it never says "beginnen": it names the step that
 * is "Jetzt dran" and leads back with "Weiter". While the return bar shows (a trip into this list)
 * the bar carries the review, so on wide screens the panel steps aside; in the phone's Mehr sheet,
 * where the bar is hidden, it stays.
 */
import { computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { reviewAge, reviewAgoKey, reviewProgress, reviewStarted, trailFor } from '../../shared/weeklyReview.js'
import { addMessages, t } from '../../shared/i18n.js'
import reviewMessages from '../../shared/messages.review.de.js'
import { load, useCoarseNow, useReviewProgress } from '../reviewProgress.js'
import PanelSection from './PanelSection.vue'

// Its texts live in the Rückblick's table (brief 0077), which this lazy chunk shares with the page.
addMessages(reviewMessages)

const route = useRoute()
const now = useCoarseNow()
const { gtd, stepRecord, steps } = useReviewProgress()
watch(() => gtd.loaded, (loaded) => {
  if (loaded) load(gtd)
}, { immediate: true })

const age = computed(() => (gtd.today ? reviewAge(gtd.summary?.last_review?.weekly, gtd.today) : null))
/** `['Zuletzt ', 'Di 03.11.', ', vor 7 Tagen.']`: the day in the text's colour. */
const last = computed(() => {
  const a = age.value
  if (!a?.day) return null
  const [before, day, after] = t('m.reviewLast', { d: t('m.followDay', { day: a.day }) })
  return [before, day, after + t(reviewAgoKey(a.days), { n: a.days })]
})
/** The review in progress: what is "Jetzt dran", or null while none runs. */
const running = computed(() => {
  const rec = stepRecord.value
  // a tick or a visit makes a review "running"; a cursor moved by "später" alone does not
  if (!gtd.loaded || !reviewStarted(rec)) return null
  const p = reviewProgress(steps.value, { cursor: rec.cursor })
  return p.allDone ? t('m.reviewRunningAll') : t('m.reviewRunning', { what: t(`rs.${p.active}short`) })
})
const barShows = computed(() => !!(gtd.loaded && trailFor(stepRecord.value, steps.value, { now: now.value, path: route.path })))
</script>

<template>
  <PanelSection :eyebrow="[t('nav.review')]" :class="{ barshows: barShows }">
    <p v-if="last" class="mnote">{{ last[0] }}<b>{{ last[1] }}</b>{{ last[2] }}</p>
    <p v-else-if="age && !running" class="mnote">{{ t('m.reviewNever') }}</p>
    <p v-if="running" class="mnote running">{{ running }}</p>
    <div v-if="running || age?.due" class="go">
      <RouterLink to="/review" class="pill">
        {{ running ? t('m.reviewGoOn') : t('m.reviewStart') }} <span class="keys" aria-hidden="true"><kbd>g</kbd><kbd>r</kbd></span>
      </RouterLink>
    </div>
  </PanelSection>
</template>

<style scoped>
.go { margin-top: 12px; }
.mnote + .running { margin-top: 6px; }
/* PillButton's look, as a link: it goes to the Rückblick page */
.pill {
  display: inline-flex; align-items: center; gap: 10px; min-height: 44px; padding: 0 18px;
  border-radius: var(--rw-radius-pill); border: 1px solid var(--rw-rule-strong);
  font-size: 13.5px; font-weight: 500; white-space: nowrap; color: var(--rw-text); text-decoration: none;
  transition: background var(--rw-dur-fast), border-color var(--rw-dur-fast);
}
@media (hover: hover) {
  .pill:hover { background: var(--rw-hover); }
}
.keys { display: inline-flex; gap: 4px; }
/* the return bar carries the review on wide screens; the phone's Mehr sheet (bar hidden) keeps it */
@media (min-width: 761px) {
  .barshows { display: none; }
}
</style>

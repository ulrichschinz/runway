/**
 * The texts only the Rückblick shows (plan M14, brief 0061; guided in brief 0077): the page, its
 * return bar in the lists (`tasks/review/ReviewTrail.vue`) and the margin's Rückblick panel. A table
 * of its own, so they travel in a lazy chunk rather than the entry (the 130 kB gzip budget while
 * both UIs ship); each of the three adds it to `t()` (`addMessages`) before it renders. Same rules as
 * `messages.de.js`: text only, keys never repeat a key of another table
 * (`frontend/tests/strings.test.js`).
 *
 * Vocabulary (brief 0077): a review step is *abgehakt*; a todo is *erledigt*; "n von 6" is always
 * how many steps are ticked, never a step's position.
 */
export default {
  'review.last': 'zuletzt {day}', 'review.ago': 'vor {n} Tagen', 'review.ago1': 'gestern', 'review.today': 'heute',
  'review.never': 'noch keiner festgehalten',
  'rs.1': 'Inbox leeren', 'rs.1w': 'Jeder Eintrag hat einen Platz.', 'rs.1s': '{n} offen', 'rs.empty': 'leer',
  'rs.2': 'Nächste Aktionen durchsehen', 'rs.2w': 'Erledigtes abhaken, Veraltetes löschen.', 'rs.2s': '{n} · {d} fällig',
  'rs.3': 'Warten auf: nachhaken', 'rs.3w': 'Wer ist dran, wann fragst du nach?', 'rs.3s': '{n} heute · {s} diese Woche',
  'rs.4': 'Projekte: jedes hat eine nächste Aktion', 'rs.4w': 'Alle aktiven Projekte sind in Bewegung.', 'rs.4stalled': 'Steckt fest: {p}',
  'rs.5': 'Irgendwann durchsehen', 'rs.5w': 'Wird etwas davon jetzt wichtig?', 'rs.5s': '{n} Ideen', 'rs.5s1': '1 Idee',
  'rs.6': 'Kalender: letzte und nächste Woche', 'rs.6w': 'Außerhalb von runway, im Kalender.', 'rs.6s': 'Kalender',
  'rs.steps': 'Die Schritte', 'rs.goTo': '{what}: {status}',
  'rs.done': 'Erledigt', 'rs.doneWhen': 'letzte 7 Tage', 'rs.doneNone': 'In den letzten sieben Tagen nichts erledigt.',
  'rs.doneMore': 'und {n} weitere · in Alle zeigen', 'rs.doneAll': 'in Alle zeigen',
  'rs.finish': 'Rückblick abschließen', 'rs.finishHint': 'speichert den Zeitpunkt für dich und für Claude',

  // the guided checklist (brief 0077)
  'rs.progress': '{n} von {total}', 'rs.progressDone': 'abgehakt', 'rs.progressAll': 'Alle {total} abgehakt',
  'rs.progressLabel': 'Fortschritt im Rückblick', 'rs.progressValue': '{n} von {total} Schritten abgehakt',
  'rs.first': 'Dein erster Rückblick. Ein Schritt nach dem anderen.',
  'rs.now': 'Jetzt dran',
  'rs.1go': 'Inbox leeren', 'rs.2go': 'Nächste durchsehen', 'rs.3go': 'Warten auf durchsehen',
  'rs.4go': 'Projekte durchsehen', 'rs.5go': 'Irgendwann durchsehen',
  'rs.1short': 'Inbox', 'rs.2short': 'Nächste', 'rs.3short': 'Warten auf', 'rs.4short': 'Projekte',
  'rs.5short': 'Irgendwann', 'rs.6short': 'Kalender',
  'rs.tick': 'Abhaken', 'rs.later': 'später', 'rs.ticked': 'abgehakt',
  'rs.byRunway': 'prüft runway',
  'rs.1until': 'hakt sich ab, sobald die Inbox leer ist',
  'rs.4until': 'hakt sich ab, sobald jedes aktive Projekt eine nächste Aktion hat',
  'rs.1stay': 'Bleibt offen, solange etwas in der Inbox liegt. Abschließen kannst du trotzdem.',
  'rs.4stay': 'Bleibt offen, solange ein Projekt feststeckt. Abschließen kannst du trotzdem.',
  'rs.autoDone': 'runway hat abgehakt',
  'rs.saidDone': '{what} abgehakt.', 'rs.saidOpen': '{what} wieder offen.',
  'rs.saidNow': 'Jetzt dran: {what}.', 'rs.saidAll': 'Alle sechs Schritte abgehakt. Du kannst den Rückblick abschließen.',
  'rs.saidLater': '{what} auf später gelegt.', 'rs.saidAuto': '{what}: runway hat abgehakt.',
  'rs.finishOpen': 'noch offen: {names}', 'rs.finishReady': 'Alles durchgesehen.',
  'rs.finished': 'Rückblick festgehalten.', 'rs.leftOpen': 'offen gelassen: {names}',
  'rs.nextOn': 'Der nächste ist ab {day} fällig.', 'rs.again': 'Nochmal durchgehen',
  'rs.doneToggle': 'Erledigt der letzten 7 Tage',

  // the return bar in the lists
  'rt.region': 'Rückblick läuft', 'rt.step': 'Rückblick · {n} von {total} abgehakt',
  'rt.stepPhone': '{n}/{total} abgehakt',
  'rt.tickBack': 'Abhaken & zurück', 'rt.back': 'Zurück zum Rückblick', 'rt.close': 'Leiste schließen',

  // moved from the entry table (brief 0077): only the Rückblick page and the margin's panel show them
  'notice.review': 'Rückblick gespeichert',
  'm.reviewLast': ['Zuletzt ', '{d}', ''], 'm.reviewAgo': ', vor {n} Tagen.', 'm.reviewAgo1': ', gestern.',
  'm.reviewToday': ', heute.', 'm.reviewNever': 'Noch kein Rückblick festgehalten.', 'm.reviewStart': 'Rückblick beginnen',
  // the margin while a review runs (no trip, so no bar): what is next, and the way back to it
  'm.reviewRunning': 'Rückblick läuft. Jetzt dran: {what}.', 'm.reviewRunningAll': 'Rückblick läuft. Alles abgehakt, nur noch abschließen.',
  'm.reviewGoOn': 'Weiter',
}

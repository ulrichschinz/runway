/**
 * The server's password rule (finding SEC-006, ADR 0044 Decision 5, brief 0067), pure, so a form
 * can say why before anything is sent. Counted in UTF-8 bytes, as the server counts: what a hash
 * reads is bytes, and 'ä' is two of them. The server stays the authority — it answers 422 for a
 * password outside the rule whatever this says.
 *
 * Message keys without a table prefix ('pw.tooShort'): each page puts its own in front.
 */

export const PASSWORD_MIN_BYTES = 8
export const PASSWORD_MAX_BYTES = 1024
// A password being given (login, the current password) may be longer: the image before brief 0067
// accepted up to 4096 bytes, and the server still does (brief 0067, R7).
export const PASSWORD_GIVEN_MAX_BYTES = 4096

const encoder = new TextEncoder()

/** @param {string} value */
export function utf8Bytes(value) {
  return encoder.encode(value ?? '').length
}

/**
 * Why `value` is not an acceptable password, or null. `isNew` (register, change) adds the
 * minimum and the 1024-byte maximum; a login has no minimum, so a password set before the rule
 * still logs in, and the 4096-byte maximum the previous image had.
 *
 * @param {string} value
 * @param {{isNew: boolean}} options
 * @returns {'pw.tooShort'|'pw.tooLong'|'pw.givenTooLong'|null}
 */
export function passwordProblem(value, { isNew }) {
  const size = utf8Bytes(value)
  if (!isNew) return size > PASSWORD_GIVEN_MAX_BYTES ? 'pw.givenTooLong' : null
  if (size > PASSWORD_MAX_BYTES) return 'pw.tooLong'
  if (size < PASSWORD_MIN_BYTES) return 'pw.tooShort'
  return null
}

/**
 * Where a successful login goes. `password_change_required` sent the person to set a new password
 * when a bcrypt-era hash had accepted a password of 72 bytes or more. Since brief 0079 the server
 * keeps the field but always says false; this honours it until the field is removed.
 *
 * @param {{password_change_required?: boolean}|undefined} answer  the login's response body
 * @param {string|null|undefined} next  the safe return path, if any
 */
export function landingAfterLogin(answer, next) {
  if (answer?.password_change_required) return '/settings?password=change'
  return next ?? '/'
}

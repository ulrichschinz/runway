import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.config import JWT_SIGNING_ALGORITHM, settings

# --- the password policy (finding SEC-006, ADR 0044 Decision 5) --------------------------------
#
# Counted in UTF-8 bytes, because bytes are what the KDF reads and what a body costs. A password
# being SET (register, change, the operator reset) is 8 to 1024 bytes. A password being GIVEN
# (login, the current password of a change) has no minimum, so an account created before the rule
# still logs in, and at most 4096 bytes: the bound the image before brief 0067 enforced (passlib's
# MAX_PASSWORD_SIZE), kept so no published client is refused by parsing a length it could send
# before (brief 0067, R7). Argon2id pre-hashes its input once, so the bound limits the work an
# unauthenticated request can ask for.
PASSWORD_MIN_BYTES = 8
PASSWORD_MAX_BYTES = 1024
PASSWORD_GIVEN_MAX_BYTES = 4096


def password_problem(value: str, *, new: bool) -> str | None:
    """Why `value` is not an acceptable password, or None. `new` (a password being set) adds the
    minimum and the lower maximum; a given one is bounded by PASSWORD_GIVEN_MAX_BYTES."""
    try:
        size = len(value.encode("utf-8"))
    except UnicodeEncodeError:
        return "password must be valid UTF-8 text"
    limit = PASSWORD_MAX_BYTES if new else PASSWORD_GIVEN_MAX_BYTES
    if size > limit:
        return f"password must be at most {limit} bytes in UTF-8"
    if new and size < PASSWORD_MIN_BYTES:
        return f"password must be at least {PASSWORD_MIN_BYTES} bytes in UTF-8"
    # No password set since brief 0067 holds one, and a published rule is not loosened in passing
    # (brief 0067, R3). A login may still carry one — that is a mismatch, 401.
    if new and "\x00" in value:
        return "password must not contain a NUL character"
    return None


# --- Argon2id ----------------------------------------------------------------------------------
#
# Measured on 2026-11-24 (brief 0067) against a budget of at most 64 MiB and at most 250 ms per
# verification on the target host, with logins hashed one at a time on the event loop (so the
# memory budget is also the peak). On the development host (Apple M5) one verification took
# 75 ms. The production host is not visible from here: `python -m app.auth` prints the same
# measurement there (docs/operations.md). Changing these makes every hash at the old parameters
# distinguishable by timing from an unknown account until it is rehashed on its next login
# (brief 0067; brief 0079): record such a change in the threat model.
# RFC 9106's memory figure with one lane, because the deploy host is a small VM where four lanes
# would buy nothing; t=3 to stay well above the OWASP floor (m=19 MiB, t=2).
ARGON2_TIME_COST = 3
ARGON2_MEMORY_KIB = 65536
ARGON2_PARALLELISM = 1

PRODUCTION_ARGON2 = PasswordHasher(
    time_cost=ARGON2_TIME_COST,
    memory_cost=ARGON2_MEMORY_KIB,
    parallelism=ARGON2_PARALLELISM,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)
# The hasher in use. Tests replace it with reduced parameters (backend/tests/conftest.py); a
# hash at other parameters still verifies, and is flagged for rehash.
_argon2 = PRODUCTION_ARGON2


def hash_password(password: str) -> str:
    """An Argon2id hash: the only scheme stored (bcrypt was removed by brief 0079)."""
    return _argon2.hash(password)


@dataclass(frozen=True)
class PasswordCheck:
    """`ok`: the password is accepted. `rehash`: the stored Argon2id hash is at other parameters;
    store `hash_password(input)` in its place."""

    ok: bool
    rehash: bool = False


_dummies: dict[tuple, str] = {}


def _dummy() -> str:
    """An Argon2id hash of a random secret at the current parameters, verified for an account that
    has no usable hash — so its login does the same work as one that has."""
    key = (_argon2.time_cost, _argon2.memory_cost, _argon2.parallelism)
    if key not in _dummies:
        _dummies[key] = hash_password(secrets.token_hex(16))
    return _dummies[key]


def prepare_dummies() -> None:
    _dummy()


def _argon2_matches(stored: str, raw: bytes) -> bool:
    try:
        return _argon2.verify(stored, raw)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def check_password(password: str, stored: str | None) -> PasswordCheck:
    """Verify `password` against `stored` — an Argon2id hash, or None for an account that does not
    exist.

    The work is the same in every case: exactly one Argon2id verification, against the stored hash
    when it is one and against a dummy otherwise. So neither the time nor the answer says whether
    the account exists (SEC-006). Anything stored that is not an Argon2id hash — a bcrypt hash from
    before brief 0067, which this image no longer verifies (brief 0079) — never matches, at the same
    cost. Malformed input is a mismatch, never an exception.
    """
    try:
        raw = password.encode("utf-8")
        encodable = True
    except UnicodeEncodeError:
        raw, encodable = b"", False
    usable = stored if stored is not None and stored.startswith("$argon2id$") else None
    matched = _argon2_matches(usable if usable is not None else _dummy(), raw)
    if not encodable or usable is None or not matched:
        return PasswordCheck(ok=False)
    return PasswordCheck(ok=True, rehash=_argon2.check_needs_rehash(usable))


# The documented budget the operator checks on the deploy host (brief 0067): per Argon2id
# verification, what the parameters were chosen against. Since brief 0079 a login is exactly one
# such verification, so the same figure bounds a whole login; `measure()` times both.
ARGON2_BUDGET_MS = 250


def measure(rounds: int = 15) -> str:
    """Median timings at this module's current parameters (in production the production ones), for
    the operator's check on the target host (`python -m app.auth`): one Argon2id verification, and a
    whole failed login — `check_password` for an unknown account, which verifies against the
    prepared dummy, exactly as a real login does. Prints nothing secret: every input is random."""
    import time

    def median(run) -> float:
        times = []
        for _ in range(rounds):
            start = time.perf_counter()
            run()
            times.append(time.perf_counter() - start)
        times.sort()
        return times[len(times) // 2] * 1000

    prepare_dummies()
    wrong = secrets.token_hex(16)
    argon2_ms = median(lambda: _argon2_matches(_dummy(), wrong.encode("ascii")))
    login_ms = median(lambda: check_password(wrong, None))
    verdict = (
        "within budget"
        if max(argon2_ms, login_ms) <= ARGON2_BUDGET_MS
        else "OVER BUDGET: lower ARGON2_TIME_COST (docs/operations.md)"
    )
    return (
        f"argon2id t={_argon2.time_cost} m={_argon2.memory_cost} KiB p={_argon2.parallelism}: "
        f"median verify {argon2_ms:.1f} ms (budget {ARGON2_BUDGET_MS} ms, 64 MiB)\n"
        f"per login (one argon2id verification, unknown account): median {login_ms:.1f} ms "
        f"(budget {ARGON2_BUDGET_MS} ms) over {rounds} rounds — {verdict}"
    )


@dataclass(frozen=True)
class TokenClaims:
    """What a verified token says. `auth_version` is None only for a token the previous image
    issued, before every token carried one (SHIM-SEC-008, ADR 0044)."""

    username: str
    expires_at: int
    auth_version: int | None


def create_access_token(username: str, *, auth_version: int) -> str:
    """A token bound to the account's current `auth_version` (finding REV-001, ADR 0044).

    Keyword-only and without a default on purpose: a token minted without knowing the account's
    version would be one a password change cannot revoke. `jti` is random and stored nowhere —
    it only makes two tokens of the same second distinguishable.
    """
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": username,
            "iat": int(now.timestamp()),
            "exp": now + timedelta(hours=settings.jwt_expire_hours),
            "jti": secrets.token_urlsafe(16),
            "auth_version": auth_version,
        },
        settings.jwt_secret,
        algorithm=JWT_SIGNING_ALGORITHM,
    )


def _version(payload: dict) -> tuple[bool, int | None]:
    """(well-formed, version). Absent is well-formed (the legacy form); anything but a positive
    int — a string, a bool, a float, null — is not."""
    if "auth_version" not in payload:
        return True, None
    value = payload["auth_version"]
    if type(value) is not int or value < 1:
        return False, None
    return True, value


def decode_token(token: str) -> TokenClaims | None:
    """The verified claims, or None for anything that is not a well-formed token of ours.

    `exp` and `sub` are required: a JWT library checks `exp` only when it is present, so before
    brief 0066 a correctly signed token without one never expired. Exactly one algorithm is
    accepted, the code's (SEC-002, ADR 0046): the token's own `alg` header selects nothing, and
    `jwk`/`jku`/`kid` headers are never read — the key is the server's and only the server's.
    """
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[JWT_SIGNING_ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError:
        return None
    username, expires_at = payload.get("sub"), payload.get("exp")
    if not isinstance(username, str) or not username or type(expires_at) is not int:
        return None
    ok, version = _version(payload)
    if not ok:
        return None
    return TokenClaims(username=username, expires_at=expires_at, auth_version=version)


if __name__ == "__main__":
    import sys

    # Operator output on a terminal, not a log line: nothing secret, the input is random.
    sys.stdout.write(measure() + "\n")

"""Passwords are hashed with Argon2id, bounded in UTF-8 bytes (finding SEC-006, ADR 0044, brief 0067),
and since the contract step (brief 0079) Argon2id is the only scheme a login verifies.

Before brief 0067 passwords went through passlib's bcrypt, which reads only the first 72 UTF-8
bytes: two passwords with the same 72-byte prefix were the same password. No password field and no
request body had a limit, an unknown account cost no hash work at all (a timing oracle for
"does this account exist"), and a NUL byte made passlib raise, so the login answered 500. Brief
0067 migrated every stored hash to Argon2id on login; brief 0079 removed bcrypt once none was left.

The legacy hashes below were produced by **passlib 1.7.4 itself** (bcrypt 4.0.1, cost 4), on
2026-11-24, before passlib was removed. They were the proof that an existing account still logged in;
since brief 0079 they are the proof that such a hash — with the right password — no longer does, and
costs what any other failed login costs. Every password here is synthetic.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from app.config import settings
from app.services import password_reset

# (password, hash) — passlib 1.7.4 CryptContext(schemes=["bcrypt"], bcrypt__rounds=4).hash(password)
LEGACY = {
    "short": (
        "correct horse battery staple",  # secret-scan: allow — synthetic test value
        "$2b$04$sOeWECW91sb9hzhzigm/6OqyvuvjbBFruzzpjZZWpYWFQeZ3zw1KG",
    ),
    "seventy_one": ("p" * 71, "$2b$04$MAe5wunAlKFg3kufaI8hne4eMGuIZZrCcehk/nOyVeKRgQju33o.O"),
    "seventy_two": ("q" * 72, "$2b$04$lb14bbhhfHUstRmqB5uA/umPEu3pkiOqJFUHh5GQ.UNb5L9VaW3WK"),
    "long_ascii": (
        "L" * 72 + "-the-suffix",
        "$2b$04$tZ7h3r7ha7OfY4jrprPiZeCrJtrxpPRukZXjTzRhwTeyMwhUlGxai",
    ),
    "long_umlaut": ("ä" * 40, "$2b$04$tVorJFWl8sfHPGdMKDfamOTCd8CEuiICpAx/oPvkhODFJIEW1mg2C"),
    "long_emoji": ("🔑" * 20, "$2b$04$ZdeMz1bztNN5Nb4u9KCbX.XJMuBXgptubn6wTDYnzvpRUKX698/ze"),
}
# The production cost passlib used by default (12): what every stored hash in a real deploy has.
LEGACY_COST_12 = (
    "production cost vector",  # secret-scan: allow — synthetic test value
    "$2b$12$4lP73D7R5jeIV4zENV3uIuKnGOJ.J/y/.IBCnzJLl8MOv3nGTrkZW",
)

GOOD = "a perfectly good passphrase"  # secret-scan: allow — synthetic test value
BACKEND = Path(__file__).parents[2]


# --- helpers -----------------------------------------------------------------------------------


def _sql(query: str, args: tuple = ()) -> list[sqlite3.Row]:
    con = sqlite3.connect(settings.db_path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(query, args).fetchall()
        con.commit()
        return rows
    finally:
        con.close()


def _open_registration() -> None:
    _sql("INSERT OR REPLACE INTO site_settings (key, value) VALUES ('allow_registration', 'true')")


def _register(client, username: str, password: str = GOOD):
    _open_registration()
    return client.post("/auth/register", json={"username": username, "password": password})


def _stored_hash(username: str) -> str:
    return _sql("SELECT hashed_password FROM users WHERE username=?", (username,))[0][0]


def _version(username: str) -> int:
    return _sql("SELECT auth_version FROM users WHERE username=?", (username,))[0][0]


def _legacy_account(client, username: str, vector: tuple[str, str]) -> str:
    """An account whose stored hash is exactly what passlib wrote."""
    assert _register(client, username).status_code == 201
    _sql("UPDATE users SET hashed_password=? WHERE username=?", (vector[1], username))
    return vector[0]


def _outdated_account(client, username: str, password: str = GOOD) -> str:
    """An account whose Argon2id hash is at other parameters than the current ones."""
    from argon2 import PasswordHasher, Type

    assert _register(client, username).status_code == 201
    stale = PasswordHasher(
        time_cost=2, memory_cost=8, parallelism=1, hash_len=32, salt_len=16, type=Type.ID
    ).hash(password)
    _sql("UPDATE users SET hashed_password=? WHERE username=?", (stale, username))
    return stale


def _login(client, username: str, password: str):
    return client.post("/auth/login", json={"username": username, "password": password})


def _audit(event: str) -> list[tuple]:
    from app import database

    con = sqlite3.connect(database.audit_db_path())
    try:
        return con.execute(
            "SELECT actor, subject, outcome, detail FROM audit_events WHERE event=?", (event,)
        ).fetchall()
    finally:
        con.close()


# --- ASGI/REST: the attack and the limits ------------------------------------------------------


class TestTheSeventyTwoBytePair:
    """Plan M2.2 acceptance: two passwords with the same 72-byte prefix and different suffixes give
    different hashes and are not interchangeable."""

    PREFIX = "x" * 72
    ONE = PREFIX + "-the-real-suffix"
    TWO = PREFIX + "-anything-else"

    def test_a_shared_prefix_does_not_log_in(self, client):
        assert _register(client, "alice", self.ONE).status_code == 201
        assert _login(client, "alice", self.ONE).status_code == 200
        assert _login(client, "alice", self.TWO).status_code == 401
        assert _login(client, "alice", self.PREFIX).status_code == 401

    def test_the_two_get_different_hashes(self, client):
        assert _register(client, "alice", self.ONE).status_code == 201
        assert _register(client, "bob", self.TWO).status_code == 201
        a, b = _stored_hash("alice"), _stored_hash("bob")
        assert a.startswith("$argon2id$") and b.startswith("$argon2id$")
        assert a != b
        from app.auth import check_password

        assert not check_password(self.TWO, a).ok
        assert not check_password(self.ONE, b).ok

    def test_a_password_change_to_a_long_password_is_argon2id_too(self, client):
        assert _register(client, "alice").status_code == 201
        token = _login(client, "alice", GOOD).json()["access_token"]
        r = client.put(
            "/auth/password",
            json={"current_password": GOOD, "new_password": self.ONE},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 200, r.text
        assert _stored_hash("alice").startswith("$argon2id$")
        assert _login(client, "alice", self.TWO).status_code == 401

    def test_a_new_long_password_may_share_the_old_ones_first_72_bytes(self, client):
        """Brief 0079: the refusal of a new password sharing the current one's first 72 bytes
        existed only for a bcrypt-accepted current password (brief 0067, R6). Argon2id saw every
        byte of both, so the change is an ordinary one."""
        assert _register(client, "dave", self.ONE).status_code == 201
        token = _login(client, "dave", self.ONE).json()["access_token"]
        r = client.put(
            "/auth/password",
            json={"current_password": self.ONE, "new_password": self.TWO},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 200, r.text
        assert _login(client, "dave", self.ONE).status_code == 401
        assert _login(client, "dave", self.TWO).status_code == 200


class TestPasswordLimitsInBytes:
    def test_a_new_password_over_the_maximum_is_refused(self, client):
        assert _register(client, "alice", "a" * 1025).status_code == 422
        assert _register(client, "bob", "a" * 1024).status_code == 201

    def test_the_maximum_counts_bytes_not_characters(self, client):
        # 342 x 'ä' is 342 characters and 684 bytes; 513 x 'ä' is 1026 bytes.
        assert _register(client, "alice", "ä" * 513).status_code == 422
        assert _register(client, "bob", "ä" * 512).status_code == 201

    def test_a_new_password_under_the_minimum_is_refused(self, client):
        assert _register(client, "alice", "seven77").status_code == 422
        # 4 characters, 8 bytes: the rule is bytes.
        assert _register(client, "bob", "ääää").status_code == 201

    def test_the_password_change_applies_the_same_rule(self, client):
        assert _register(client, "alice").status_code == 201
        token = _login(client, "alice", GOOD).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        for bad in ("short", "a" * 1025):
            r = client.put(
                "/auth/password",
                json={"current_password": GOOD, "new_password": bad},
                headers=headers,
            )
            assert r.status_code == 422, bad
        assert _login(client, "alice", GOOD).status_code == 200

    def test_login_keeps_no_minimum_so_an_old_short_password_still_works(self, client):
        from app.auth import hash_password

        assert _register(client, "alice").status_code == 201
        # A password set before the 8-byte rule, as its Argon2id hash: it still logs in.
        _sql("UPDATE users SET hashed_password=? WHERE username=?", (hash_password("pw"), "alice"))
        assert _login(client, "alice", "pw").status_code == 200

    def test_the_given_maximum_is_4096_bytes(self, client):
        """Brief 0067, R7: a password being GIVEN (login, current password) may be up to 4096 bytes,
        the bound the image before it enforced; one being SET at most 1024."""
        assert _register(client, "erin").status_code == 201
        assert _login(client, "erin", "a" * 4096).status_code == 401
        assert _login(client, "erin", "a" * 4097).status_code == 422
        assert _login(client, "erin", "ä" * 2049).status_code == 422

    def test_an_oversized_login_is_refused_before_any_hash_or_query(self, client, monkeypatch):
        """Plan M2.2: "Überlange Requests werden vor KDF/DB-Arbeit mit 4xx abgewiesen". The patch
        goes on the name the ROUTER calls (it imports `check_password` directly — patching
        `app.auth` would not reach it), and every SQL statement is counted. FastAPI opens the
        injected connection before the body is validated, so the claim is "no statement", not "no
        connection"."""
        assert _register(client, "alice").status_code == 201
        import aiosqlite

        from app.routers import auth as auth_router

        def boom(*_a: Any, **_k: Any):
            raise AssertionError("password work ran for an oversized password")

        statements: list[str] = []
        real_execute = aiosqlite.Connection.execute

        def counting_execute(self, sql, *a: Any, **k: Any):
            statements.append(sql)
            return real_execute(self, sql, *a, **k)

        monkeypatch.setattr(auth_router, "check_password", boom)
        monkeypatch.setattr(aiosqlite.Connection, "execute", counting_execute)
        r = _login(client, "alice", "a" * 4097)
        assert r.status_code == 422
        assert statements == []
        # The probe itself is live: an ordinary login does reach both.
        with pytest.raises(AssertionError, match="password work ran"):
            _login(client, "alice", GOOD)
        assert statements

    def test_a_password_that_is_not_encodable_is_refused(self):
        """A lone surrogate is valid JSON and not UTF-8. Over HTTP pydantic already refuses it as
        `string_unicode` — and FastAPI's own 422 renderer then fails to encode the echoed input,
        a 500 for ANY string field (pre-existing, recorded in brief 0067, not this change's
        surface). The policy itself refuses it, so no code path can hash it."""
        from app.auth import password_problem

        assert password_problem("abcdefgh\ud800", new=True) is not None
        assert password_problem("abcdefgh\ud800", new=False) is not None


class TestTheBodyLimit:
    def test_a_declared_oversized_auth_body_is_413(self, client):
        body = b'{"username": "alice", "password": "' + b"a" * 20000 + b'"}'
        r = client.post("/auth/login", content=body, headers={"Content-Type": "application/json"})
        assert r.status_code == 413
        assert "x-request-id" in {k.lower() for k in r.headers}

    def test_a_chunked_oversized_auth_body_is_413(self, client):
        def chunks():
            yield b'{"username": "alice", "password": "'
            for _ in range(40):
                yield b"a" * 1024
            yield b'"}'

        r = client.post(
            "/auth/login", content=chunks(), headers={"Content-Type": "application/json"}
        )
        assert r.status_code == 413

    def test_the_rest_of_the_api_has_the_nginx_default(self, client, auth):
        big = "d" * (1024 * 1024 + 10)
        r = client.post("/tasks", json={"description": big}, headers=auth)
        assert r.status_code == 413
        ok = client.post("/tasks", json={"description": "d" * 30000}, headers=auth)
        assert ok.status_code != 413

    def test_a_normal_login_passes(self, client):
        assert _register(client, "alice").status_code == 201
        assert _login(client, "alice", GOOD).status_code == 200


class TestNulBytes:
    def test_a_nul_byte_on_a_known_account_is_401_not_500(self, client):
        assert _register(client, "alice").status_code == 201
        assert _login(client, "alice", "correct\x00horse").status_code == 401

    def test_a_nul_byte_on_a_bcrypt_account_is_401_not_500(self, client):
        _legacy_account(client, "alice", LEGACY["short"])
        assert _login(client, "alice", "correct\x00horse").status_code == 401

    def test_a_nul_byte_on_an_unknown_account_is_401(self, client):
        assert _login(client, "nobody", "abc\x00def").status_code == 401


class TestNulInANewPassword:
    """R3 of brief 0067: a NUL byte in a password being set is refused."""

    NUL = "abcdefgh\x00ijk"

    def test_register_with_nul_is_422(self, client):
        assert _register(client, "bob", self.NUL).status_code == 422
        assert _sql("SELECT COUNT(*) FROM users WHERE username='bob'")[0][0] == 0

    def test_change_to_nul_is_422(self, client):
        assert _register(client, "bob").status_code == 201
        token = _login(client, "bob", GOOD).json()["access_token"]
        r = client.put(
            "/auth/password",
            json={"current_password": GOOD, "new_password": self.NUL},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 422
        assert _login(client, "bob", GOOD).status_code == 200

    def test_the_policy_itself(self):
        from app.auth import password_problem

        assert password_problem(self.NUL, new=True) is not None
        # A login may still carry one: it is a mismatch (401), never a 500.
        assert password_problem(self.NUL, new=False) is None


# --- the contract step: a bcrypt hash no longer verifies (brief 0079) --------------------------


class TestABcryptHashIsRefused:
    """Every stored hash in production was Argon2id on 2026-12-17; brief 0079 removed bcrypt. A
    bcrypt hash left in `users` (a restored old backup, a row written by hand) must simply fail:
    the same 401 as a wrong password, never rehashed, never a 500, at the same cost."""

    @pytest.mark.parametrize("name", list(LEGACY))
    def test_the_right_password_no_longer_logs_in(self, client, name):
        password = _legacy_account(client, "alice", LEGACY[name])
        r = _login(client, "alice", password)
        assert (r.status_code, r.text) == (401, '{"detail":"Invalid credentials"}')
        assert _stored_hash("alice") == LEGACY[name][1]
        assert _audit("auth.password.rehashed") == []

    def test_the_production_cost_vector_no_longer_logs_in(self, client):
        password = _legacy_account(client, "alice", LEGACY_COST_12)
        assert _login(client, "alice", password).status_code == 401
        assert _stored_hash("alice") == LEGACY_COST_12[1]

    def test_the_failure_is_audited_like_any_other(self, client):
        password = _legacy_account(client, "alice", LEGACY["short"])
        _login(client, "alice", password)
        assert _audit("auth.login.failed") == [("alice", None, "failure", None)]

    def test_it_is_no_current_password_for_a_change(self, client):
        password = _legacy_account(client, "alice", LEGACY["short"])
        from app.auth import create_access_token

        token = create_access_token("alice", auth_version=_version("alice"))
        r = client.put(
            "/auth/password",
            json={"current_password": password, "new_password": GOOD},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 400
        assert _stored_hash("alice") == LEGACY["short"][1]

    def test_bcrypt_is_not_a_dependency_any_more(self):
        """The `bcrypt` package left the intent and both locks with the contract step."""
        for name in ("requirements.txt", "requirements.lock", "requirements-dev.lock"):
            text = (BACKEND / name).read_text()
            assert "\nbcrypt==" not in text and not text.startswith("bcrypt=="), name


# --- rehash-on-login: an Argon2id hash at old parameters ---------------------------------------


class TestRehashOnLogin:
    def test_an_outdated_hash_is_rehashed_once(self, client):
        stale = _outdated_account(client, "alice")
        before = _version("alice")
        r = _login(client, "alice", GOOD)
        assert r.status_code == 200, r.text
        # Deprecated and always false since brief 0079: kept so no client breaks.
        assert r.json()["password_change_required"] is False
        stored = _stored_hash("alice")
        assert stored.startswith("$argon2id$") and stored != stale
        # The same password, so no session ends.
        assert _version("alice") == before
        # And it keeps working, at the current parameters, without a second rehash.
        assert _login(client, "alice", GOOD).status_code == 200
        assert _stored_hash("alice") == stored

    def test_the_rehash_is_audited(self, client):
        _outdated_account(client, "alice")
        _login(client, "alice", GOOD)
        assert [row[2] for row in _audit("auth.password.rehashed")] == ["success"]

    def test_a_current_hash_is_not_rehashed(self, client):
        assert _register(client, "alice").status_code == 201
        stored = _stored_hash("alice")
        assert _login(client, "alice", GOOD).status_code == 200
        assert _stored_hash("alice") == stored
        assert _audit("auth.password.rehashed") == []

    def test_a_wrong_password_on_an_outdated_hash_changes_nothing(self, client):
        stale = _outdated_account(client, "alice")
        assert _login(client, "alice", "not the password at all").status_code == 401
        assert _stored_hash("alice") == stale

    def test_the_old_token_survives_the_rehash(self, client):
        stale = _outdated_account(client, "alice")
        from app.auth import create_access_token

        token = create_access_token("alice", auth_version=_version("alice"))
        assert _login(client, "alice", GOOD).status_code == 200
        assert _stored_hash("alice") != stale
        assert (
            client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
        )


# --- no user-existence oracle ------------------------------------------------------------------


class TestUniformWork:
    """Every login costs exactly one Argon2id verification, whatever the account and whatever is
    stored for it."""

    @pytest.fixture
    def work(self, monkeypatch) -> list[str]:
        from argon2 import PasswordHasher

        calls: list[str] = []
        real_verify = PasswordHasher.verify

        def verify(self, *a: Any, **k: Any):
            calls.append("argon2")
            return real_verify(self, *a, **k)

        monkeypatch.setattr(PasswordHasher, "verify", verify)
        return calls

    def _cost(self, client, work: list[str], username: str, password: str) -> list[str]:
        work.clear()
        r = _login(client, username, password)
        assert r.status_code == 401
        return sorted(work)

    def test_unknown_wrong_bcrypt_garbage_and_argon2_cost_the_same(self, client, work):
        legacy = _legacy_account(client, "legacy", LEGACY["short"])
        assert _register(client, "modern").status_code == 201
        assert _stored_hash("modern").startswith("$argon2id$")
        assert _register(client, "garbage").status_code == 201
        _sql("UPDATE users SET hashed_password='not a hash' WHERE username='garbage'")
        costs = [
            self._cost(client, work, "nobody-at-all", "whatever it is"),
            self._cost(client, work, "legacy", "whatever it is"),
            # The bcrypt account's RIGHT password is a failure of the same cost.
            self._cost(client, work, "legacy", legacy),
            self._cost(client, work, "modern", "whatever it is"),
            self._cost(client, work, "garbage", "whatever it is"),
        ]
        assert costs == [["argon2"]] * len(costs)

    def test_the_answer_is_the_same(self, client):
        _legacy_account(client, "legacy", LEGACY["short"])
        assert _register(client, "modern").status_code == 201
        answers = {
            (r.status_code, r.text)
            for r in (
                _login(client, "nobody", "whatever it is"),
                _login(client, "legacy", "whatever it is"),
                _login(client, "legacy", LEGACY["short"][0]),
                _login(client, "modern", "whatever it is"),
                _login(client, "legacy", "x" * 80),
            )
        }
        assert answers == {(401, '{"detail":"Invalid credentials"}')}


# --- unit: parameters, the policy, the check ---------------------------------------------------


class TestKdfUnit:
    def test_production_parameters_are_the_documented_ones(self):
        from app import auth

        assert (auth.ARGON2_TIME_COST, auth.ARGON2_MEMORY_KIB, auth.ARGON2_PARALLELISM) == (
            auth.PRODUCTION_ARGON2.time_cost,
            auth.PRODUCTION_ARGON2.memory_cost,
            auth.PRODUCTION_ARGON2.parallelism,
        )
        # The floor of the OWASP Password Storage Cheat Sheet's Argon2id table.
        assert auth.ARGON2_MEMORY_KIB >= 19456
        assert auth.ARGON2_TIME_COST >= 2

    def test_one_hash_at_production_parameters(self):
        """The only test that runs the production work factor (RISK-TEST-003): correctness, not
        latency. Every other test runs the reduced parameters of conftest.py."""
        from argon2 import PasswordHasher

        from app import auth

        hasher: PasswordHasher = auth.PRODUCTION_ARGON2
        stored = hasher.hash(GOOD)
        assert stored.startswith(
            f"$argon2id$v=19$m={auth.ARGON2_MEMORY_KIB},t={auth.ARGON2_TIME_COST},"
            f"p={auth.ARGON2_PARALLELISM}$"
        )
        assert hasher.verify(stored, GOOD)
        # The reduced test hasher is genuinely reduced, and a production hash read by it is
        # flagged for rehash, never silently accepted as current.
        assert auth._argon2.memory_cost < auth.ARGON2_MEMORY_KIB
        assert auth._argon2.check_needs_rehash(stored)

    def test_the_check(self):
        from app.auth import check_password, hash_password

        stored = hash_password(GOOD)
        assert check_password(GOOD, stored).ok
        assert not check_password(GOOD, stored).rehash
        assert not check_password(GOOD + "x", stored).ok
        assert not check_password(GOOD, None).ok

    def test_the_bcrypt_machinery_is_gone(self):
        from app import auth, database

        for name in (
            "legacy_bcrypt_hash",
            "LEGACY_BCRYPT_COST",
            "BCRYPT_INPUT_BYTES",
            "KdfPhase",
            "kdf_phase",
            "KDF_SOAK",
            "LONG_BCRYPT_WINDOW",
            "hash_for",
            "new_password_problem",
            "keeps_the_ambiguous_prefix",
            "LOGIN_BUDGET_MS",
        ):
            assert not hasattr(auth, name), name
        assert not hasattr(database, "get_password_kdf_expand_at")
        assert not hasattr(database, "KDF_EXPAND_KEY")

    def test_real_constants(self):
        from app import auth

        assert (auth.PASSWORD_MIN_BYTES, auth.PASSWORD_MAX_BYTES) == (8, 1024)
        assert auth.PASSWORD_GIVEN_MAX_BYTES == 4096

    @pytest.mark.parametrize(
        ("value", "new", "problem"),
        [
            ("a" * 8, True, False),
            ("a" * 7, True, True),
            ("a" * 7, False, False),
            ("", False, False),
            ("a" * 1024, True, False),
            ("a" * 1025, False, False),
            ("a" * 4096, False, False),
            ("a" * 4097, False, True),
            ("ä" * 512, True, False),
            ("ä" * 513, True, True),
            ("\ud800abcdefgh", True, True),
            # Brief 0079: no 72-byte limit is left on a password being set.
            ("x" * 72 + "-a-long-suffix", True, False),
        ],
    )
    def test_password_problem(self, value, new, problem):
        from app.auth import password_problem

        assert (password_problem(value, new=new) is not None) is problem

    def test_an_unrecognised_hash_never_verifies(self):
        from app.auth import check_password

        stored_values = [
            "",
            "plain",
            "$argon2id$garbage",
            "$2b$04$short",
            None,
            *(stored for _, stored in LEGACY.values()),
            LEGACY_COST_12[1],
        ]
        for stored in stored_values:
            assert not check_password("anything at all", stored).ok
        for password, stored in LEGACY.values():
            assert not check_password(password, stored).ok

    def test_a_non_encodable_password_never_verifies(self):
        from app.auth import check_password, hash_password

        stored = hash_password("abcdefgh")
        assert not check_password("abcdefgh\ud800", stored).ok


# --- DB integration and parallel -------------------------------------------------------------


class TestTheRetiredTimelineRow:
    """`site_settings.password_kdf_expand_at` anchored brief 0067's timeline. Brief 0079 neither
    writes nor reads it, and leaves an existing one alone: an image before 0079, rolled back to,
    reads it and stays past its soak (deleting it would restart a week of bcrypt writes)."""

    def test_a_fresh_database_gets_no_row(self, client):
        assert _sql("SELECT value FROM site_settings WHERE key='password_kdf_expand_at'") == []

    def test_an_existing_row_survives_a_boot_untouched(self, client):
        import asyncio

        from app.database import init_db

        _sql(
            "INSERT INTO site_settings (key, value) VALUES ('password_kdf_expand_at', '1795679427')"
        )
        asyncio.run(init_db())
        rows = _sql("SELECT value FROM site_settings WHERE key='password_kdf_expand_at'")
        assert [r[0] for r in rows] == ["1795679427"]


class TestRehashCompareAndSwap:
    def test_a_rehash_does_not_overwrite_a_changed_password(self, client):
        import asyncio

        import aiosqlite

        from app.database import rehash_password

        stale = _outdated_account(client, "alice")
        _sql("UPDATE users SET hashed_password=? WHERE username='alice'", ("changed meanwhile",))

        async def attempt() -> bool:
            async with aiosqlite.connect(settings.db_path) as db:
                return await rehash_password(db, "alice", stale, "$argon2id$new")

        assert asyncio.run(attempt()) is False
        assert _stored_hash("alice") == "changed meanwhile"

    def test_a_login_racing_a_password_change_never_resurrects_the_old_password(
        self, client, monkeypatch
    ):
        """The login verifies the outdated hash, then a password change commits, then the login's
        rehash runs: the compare-and-swap must find the hash changed and write nothing."""
        _outdated_account(client, "alice")
        from app.routers import auth as auth_router

        verified = threading.Event()
        changed = threading.Event()
        real_check = auth_router.check_password

        def slow_check(*a: Any, **k: Any):
            result = real_check(*a, **k)
            if a and a[0] == GOOD and not verified.is_set():
                verified.set()
                assert changed.wait(10)
            return result

        monkeypatch.setattr(auth_router, "check_password", slow_check)
        results: dict[str, int] = {}

        def login() -> None:
            results["login"] = _login(client, "alice", GOOD).status_code

        t = threading.Thread(target=login, name="login")
        t.start()
        assert verified.wait(10)
        _sql(
            "UPDATE users SET hashed_password=?, auth_version=auth_version+1 WHERE username='alice'",
            ("$argon2id$changed-by-the-owner",),
        )
        changed.set()
        t.join(10)
        assert results["login"] == 200
        assert _stored_hash("alice") == "$argon2id$changed-by-the-owner"


# --- the operator reset and the measurement ----------------------------------------------------


class TestTheOperatorResetEntryPoint:
    """R4 of brief 0067: the recovery path is the command the runbook prints, run as the operator
    runs it — not a copy of its SQL. Since brief 0079 it is also the way back for an account whose
    stored hash is bcrypt."""

    TEMPORARY = "temporary pass 42"  # secret-scan: allow — synthetic test value

    def _run(self, monkeypatch, argv: list[str], typed: list[str]) -> int:
        import getpass

        answers = iter(typed)
        monkeypatch.setattr(getpass, "getpass", lambda prompt="": next(answers))
        return password_reset.main(argv)

    def test_it_recovers_a_bcrypt_account(self, client, monkeypatch):
        password = _legacy_account(client, "alice", LEGACY["long_ascii"])
        from app.auth import create_access_token

        token = create_access_token("alice", auth_version=_version("alice"))
        assert _login(client, "alice", password).status_code == 401
        before = _version("alice")

        assert self._run(monkeypatch, ["alice"], [self.TEMPORARY, self.TEMPORARY]) == 0
        assert _version("alice") == before + 1
        assert _stored_hash("alice").startswith("$argon2id$")
        r = _login(client, "alice", self.TEMPORARY)
        assert r.status_code == 200
        assert r.json()["password_change_required"] is False
        assert (
            client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
        )
        assert ("operator", "alice", "success") in [
            row[:3] for row in _audit("auth.password.changed")
        ]

    def test_it_sets_a_long_password_whole(self, client, monkeypatch):
        """No 72-byte limit any more (brief 0079): a long temporary password is stored and
        verified whole."""
        assert _register(client, "alice").status_code == 201
        long = "z" * 80
        assert self._run(monkeypatch, ["alice"], [long, long]) == 0
        assert _stored_hash("alice").startswith("$argon2id$")
        assert _login(client, "alice", long).status_code == 200
        assert _login(client, "alice", "z" * 72 + "-other!!").status_code == 401

    @pytest.mark.parametrize(
        ("argv", "typed"),
        [
            (["nobody"], ["temporary pass 42", "temporary pass 42"]),
            (["alice"], ["temporary pass 42", "temporary pass 43"]),
            (["alice"], ["short", "short"]),
            ([], []),
        ],
        ids=["unknown-account", "mismatch", "policy", "no-account-given"],
    )
    def test_it_changes_nothing_when_refused(self, client, monkeypatch, argv, typed):
        assert _register(client, "alice").status_code == 201
        before = (_stored_hash("alice"), _version("alice"))
        assert self._run(monkeypatch, argv, typed) != 0
        assert (_stored_hash("alice"), _version("alice")) == before

    def test_the_runbook_runs_this_entry_point_and_no_stdin_script(self):
        text = (BACKEND.parent / "docs" / "operations.md").read_text()
        assert "docker compose exec -it backend python -m app.services.password_reset" in text
        assert "python - <<" not in text


class TestTheMeasurement:
    """R5 of brief 0067: the operator's budget check times what a login costs. Since brief 0079 that
    is one Argon2id verification, so the per-login figure has the Argon2id budget."""

    def test_it_times_a_whole_failed_login(self, monkeypatch):
        from app import auth

        calls: list[tuple] = []
        real = auth.check_password

        def spy(password: str, stored: Any):
            calls.append((stored,))
            return real(password, stored)

        monkeypatch.setattr(auth, "check_password", spy)
        out = auth.measure(rounds=3)
        assert calls and all(stored is None for (stored,) in calls)
        assert "per login" in out and f"{auth.ARGON2_BUDGET_MS} ms" in out
        assert "argon2id" in out and "bcrypt" not in out

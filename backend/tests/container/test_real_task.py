"""Container-tier tests: the REAL Taskwarrior binary.

The unit tier fakes Taskwarrior at the ``task_runner._run`` seam, which covers everything
this repository owns. It cannot cover what the binary itself does — its urgency
algorithm, its date parsing, its argument grammar, and the per-user isolation that rests
entirely on the ``TASKDATA`` environment variable handed to a subprocess.

These tests run only inside ``backend/Dockerfile.test``, where a real ``task`` exists.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.config import settings
from app.models import TaskCreate
from app.services import task_service, user_service
from app.task_storage import LAYOUT_STORAGE_ID, Account, TaskStore, new_storage_id
from tests.container.conftest import store_of

pytestmark = pytest.mark.container


# The two synthetic accounts' stores, provisioned per test by `real_data_root`. Since brief
# 0065 (SEC-001) the service takes a resolved store, never a username.
S: dict[str, TaskStore] = {}


@pytest.fixture(autouse=True)
def real_data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the service at a throwaway data root and provision users in it."""
    monkeypatch.setattr(settings, "data_root", tmp_path)
    S.clear()
    for number, name in enumerate(("alice", "bob"), start=1):
        account = Account(number, name, new_storage_id(), LAYOUT_STORAGE_ID)
        S[name] = user_service.provision_store(account)
    return tmp_path


def _task_dirs(root: Path) -> dict[str, Path]:
    return {name: store.path for name, store in S.items()}


class TestTheBinaryItself:
    def test_taskwarrior_is_present_and_is_version_3(self):
        """The engine assumption, made explicit.

        Taskwarrior 3 replaced the flat-file store with TaskChampion/SQLite. A silent
        downgrade to 2.x would change the storage format under the users' data.
        """
        assert shutil.which("task"), "the task binary is missing from this image"
        task_bin = shutil.which("task")
        version = subprocess.run(  # noqa: S603  # absolute path resolved above
            [task_bin, "--version"], capture_output=True, text=True, timeout=10
        ).stdout.strip()
        assert version.startswith("3."), f"expected Taskwarrior 3.x, got {version!r}"

    def test_the_taskrc_template_is_installed_for_each_user(self, real_data_root):
        for _name, directory in _task_dirs(real_data_root).items():
            taskrc = directory / ".taskrc"
            assert taskrc.is_file()
            assert "urgency.user.tag.next.coefficient" in taskrc.read_text()


class TestRoundTrip:
    def test_a_created_task_can_be_read_back(self):
        created = task_service.create_task(S["alice"], TaskCreate(description="real task"))
        fetched = task_service.get_task(S["alice"], created.uuid)
        assert fetched.description == "real task"
        assert fetched.status == "pending"

    def test_attributes_survive_the_binary(self):
        created = task_service.create_task(
            S["alice"],
            TaskCreate(description="attributed", project="runway", tags=["next"], priority="H"),
        )
        fetched = task_service.get_task(S["alice"], created.uuid)
        assert fetched.project == "runway"
        assert "next" in fetched.tags
        assert fetched.priority == "H"

    def test_completing_removes_a_task_from_the_pending_list(self):
        created = task_service.create_task(S["alice"], TaskCreate(description="finish me"))
        task_service.complete_task(S["alice"], created.uuid)
        pending = task_service.list_tasks(S["alice"], ["status:pending"])
        assert created.uuid not in [t.uuid for t in pending]


class TestUrgency:
    """Urgency is Taskwarrior's, computed from the checked-in coefficients."""

    def test_the_next_tag_outranks_the_someday_tag(self):
        task_service.create_task(S["alice"], TaskCreate(description="soon", tags=["next"]))
        task_service.create_task(S["alice"], TaskCreate(description="later", tags=["someday"]))
        by_description = {t.description: t.urgency for t in task_service.list_tasks(S["alice"])}
        assert by_description["soon"] > by_description["later"]

    def test_the_list_is_returned_in_descending_urgency_order(self):
        for description, tags in [("c", ["someday"]), ("a", ["next"]), ("b", [])]:
            task_service.create_task(S["alice"], TaskCreate(description=description, tags=tags))
        urgencies = [t.urgency for t in task_service.list_tasks(S["alice"])]
        assert urgencies == sorted(urgencies, reverse=True)

    def test_urgency_is_non_zero_so_the_coefficients_are_actually_loaded(self):
        created = task_service.create_task(S["alice"], TaskCreate(description="u", tags=["next"]))
        assert task_service.get_task(S["alice"], created.uuid).urgency > 10


class TestCrossTenantIsolation:
    """The only boundary between users is three environment variables on a subprocess.

    There is no database row-level check, no ownership column and no second gate. If
    these fail, one user can read or write another user's tasks.
    """

    def test_a_users_tasks_are_invisible_to_another_user(self):
        task_service.create_task(S["alice"], TaskCreate(description="alice private"))
        bob_tasks = [t.description for t in task_service.list_tasks(S["bob"])]
        assert "alice private" not in bob_tasks

    def test_a_task_uuid_from_one_user_cannot_be_read_by_another(self):
        created = task_service.create_task(S["alice"], TaskCreate(description="alice private"))
        with pytest.raises(ValueError, match="Task not found"):
            task_service.get_task(S["bob"], created.uuid)

    def test_each_user_gets_a_separate_store_on_disk(self, real_data_root):
        task_service.create_task(S["alice"], TaskCreate(description="hers"))
        dirs = _task_dirs(real_data_root)
        assert any(dirs["alice"].rglob("*.sqlite3"))

    def test_an_rc_shaped_description_is_stored_as_text(self):
        """FINDING SEC-3, closed against the real binary on 2026-08-25.

        This test used to assert the opposite. The override WAS honoured — confirmed on
        2026-08-05 — and what stopped it being exploitable was an accident of Taskwarrior's
        own grammar: the override consumed the description, so `task add` had no text left
        and refused. A third-party argument parser rejecting the payload for us is not a
        control, and it could change in any release. Taskwarrior 3.5.0 is a different
        version than the one that investigation ran against.

        Now the description travels after `--`, where Taskwarrior stops interpreting
        options. The payload is data.
        """
        task_service.create_task(S["bob"], TaskCreate(description="bob private note"))
        payload = f"rc.data.location={S['bob'].path}"

        created = task_service.create_task(S["alice"], TaskCreate(description=payload))
        assert created.description == payload, "the override should be stored verbatim"

        alice = [t.description for t in task_service.list_tasks(S["alice"])]
        assert payload in alice
        assert "bob private note" not in alice, "the store was redirected"

    def test_the_redirect_no_longer_reaches_another_users_store(self, real_data_root):
        """The decisive test, inverted. Alice writes an override naming Bob's directory and
        Bob's store must be untouched — no new file, no new task, nothing."""
        task_service.create_task(S["bob"], TaskCreate(description="bob private note"))
        bob_dir = S["bob"].path
        before = sorted(f.name for f in bob_dir.rglob("*") if f.is_file())

        payload = f"rc.data.location={bob_dir}"
        # Both paths that carry free text: add, and the annotate path that used to be the
        # sharp edge because it applied the override and still returned success.
        alice_task = task_service.create_task(S["alice"], TaskCreate(description=payload))
        task_service.annotate_task(S["alice"], alice_task.uuid, payload)

        after_files = sorted(f.name for f in bob_dir.rglob("*") if f.is_file())
        assert after_files == before, "alice's command touched bob's data directory"

        bob_tasks = [t.description for t in task_service.list_tasks(S["bob"])]
        assert bob_tasks == ["bob private note"]

    def test_an_rc_shaped_annotation_is_stored_as_annotation_text(self):
        """The annotate path was the sharp edge: it returned success while applying the
        override, so a user could run Taskwarrior against another store and get a 200.
        Now the text is text."""
        payload = f"rc.data.location={S['bob'].path}"
        created = task_service.create_task(S["alice"], TaskCreate(description="host"))
        task = task_service.annotate_task(S["alice"], created.uuid, payload)
        assert [a.description for a in task.annotations] == [payload]

    def test_annotating_another_users_task_still_fails(self):
        """The uuid is a filter, not free text, so the isolation that always held must
        still hold: alice cannot reach bob's task at all."""
        bob_task = task_service.create_task(S["bob"], TaskCreate(description="bob private note"))
        with pytest.raises((ValueError, RuntimeError)):
            task_service.annotate_task(S["alice"], bob_task.uuid, "sneaky")

        after = task_service.get_task(S["bob"], bob_task.uuid)
        assert after.annotations == []
        assert after.description == "bob private note"

    def test_an_rc_override_embedded_after_real_text_is_inert(self):
        """The old containment argument was that a description is ONE argv token, so the
        whole string became the override's value. That argument is gone — the string is
        text now, whatever its shape — and this asserts the outcome rather than the
        accident."""
        payload = f"rc.data.location={S['bob'].path} buy milk"
        created = task_service.create_task(S["alice"], TaskCreate(description=payload))
        assert created.description == payload

    def test_the_choke_point_refuses_an_override_in_a_structural_position(self):
        """Defence in depth, against the real binary: `--` covers free text, and this
        covers the positions that must stay parseable."""
        from app.services import task_runner

        with pytest.raises(task_runner.UnsafeArgument):
            task_runner.export_tasks(S["alice"], [f"rc.data.location={S['bob'].path}"])


# The Taskwarrior major.minor the SEC-007 evidence was taken on (brief 0074). An archive-snapshot
# bump that brings another one fails `test_the_binary_is_the_version_the_date_evidence_covers`
# until someone re-runs the date regression below, and the audit's probe, against the new binary.
DATE_EVIDENCE_VERSION = "3.5"

DATE_FIELDS = ("due", "scheduled", "wait", "until")


def _files(directory: Path) -> list[str]:
    return sorted(str(f.relative_to(directory)) for f in directory.rglob("*") if f.is_file())


class TestDateValuesAreOneArgument:
    """Finding SEC-007, rejected — kept as a regression for every date field (brief 0074, plan M9).

    The hypothesis: `_build_args` emits a date as `due:<value>` *before* `--`, and
    `reject_structural_tokens` only refuses a token that starts with `rc.`, so a value such as
    `2026-01-01 rc.data.location=<victim>` would redirect the store if Taskwarrior re-lexed the
    element. Taskwarrior 3.5.0 does lex a date value (`now + 1d` evaluates) but drops an embedded
    override. These tests call `task_runner` directly, past the service's date grammar, so they
    hold the *binary's* behaviour; the grammar is defence in depth on top.

    If one of them goes red after an upgrade, that is a **new** finding with its own attack path —
    not SEC-007 reinterpreted (plan M9). Do not loosen the assertion; open the finding.
    """

    @pytest.fixture
    def victim(self, real_data_root: Path) -> Path:
        """An empty directory: any store Taskwarrior opens here leaves a file behind."""
        directory = real_data_root / "victim"
        directory.mkdir()
        return directory

    @pytest.fixture
    def rc_loaded(self, real_data_root: Path) -> Path:
        """The file `evil_rc`'s launch hook creates: it exists only if the rc file was loaded."""
        return real_data_root / "rc-loaded"

    @pytest.fixture
    def evil_rc(self, real_data_root: Path, victim: Path, rc_loaded: Path) -> Path:
        """An rc file whose load is observable on add *and* modify.

        `data.location` alone proves nothing: TASKDATA, which `_run` always sets, outranks it, so
        a loaded file would leave `victim` empty (third review of brief 0074). Hence two signals
        TASKDATA does not override: an `on-launch` hook that creates `rc_loaded` on every command,
        and `default.project=PWNED` on every add. Both are shown to fire by the controls below.
        """
        # The hook must sit on an exec-capable filesystem; under the deploy hardening /tmp is
        # noexec, so the container check provides RUNWAY_TEST_HOOK_DIR for this alone.
        hook_root = os.environ.get("RUNWAY_TEST_HOOK_DIR")
        hooks = (
            (Path(hook_root) / real_data_root.name) if hook_root else real_data_root / "evilhooks"
        )
        hooks.mkdir()
        hook = hooks / "on-launch.rc-loaded"
        hook.write_text(f"#!/bin/sh\ntouch '{rc_loaded}'\n")
        hook.chmod(0o755)
        rc = real_data_root / "evilrc"
        rc.write_text(
            f"data.location={victim}\ndefault.project=PWNED\nhooks=on\nhooks.location={hooks}\n"
        )
        return rc

    @staticmethod
    def _payloads(victim: Path, evil_rc: Path, marker: Path) -> list[str]:
        return [
            f"2026-01-01 rc.data.location={victim}",
            f"2026-01-01\trc.data.location={victim}",
            f"2026-01-01\nrc.data.location={victim}",
            f"rc.data.location={victim}",
            f"now + rc.data.location={victim}",
            f"2026-01-01 rc:{evil_rc}",
            # The colon spelling of an override, which Taskwarrior honours standalone
            # (`test_the_harness_can_see_a_colon_redirect`), as the whole value and embedded;
            # and the rc-file form as the whole value (second review of brief 0074).
            f"rc.data.location:{victim}",
            f"2026-01-01 rc.data.location:{victim}",
            f"now+rc.data.location:{victim}",
            "rc.data.location:..",
            f"rc:{evil_rc}",
            f"$(touch {marker})",
            f"`touch {marker}`",
            f"2026-01-01;touch {marker}",
        ]

    def test_the_binary_is_the_version_the_date_evidence_covers(self):
        """The upgrade re-open trigger, made executable (plan M9).

        On a failure: run this class, and the probe recorded in brief 0074, against the new
        binary; if nothing redirects, set DATE_EVIDENCE_VERSION in the same change and say so in
        its brief. If anything redirects, open a new finding (docs/operations.md, "Upgrading
        Taskwarrior").
        """
        task_bin = shutil.which("task")
        assert task_bin
        version = subprocess.run(  # noqa: S603  # absolute path resolved above
            [task_bin, "--version"], capture_output=True, text=True, timeout=10
        ).stdout.strip()
        major_minor = ".".join(version.split(".")[:2])
        assert major_minor == DATE_EVIDENCE_VERSION, (
            f"Taskwarrior {version} is not the {DATE_EVIDENCE_VERSION}.x the SEC-007 date evidence "
            "covers: re-run the date regression and the grammar probe against it (brief 0074)"
        )

    @staticmethod
    def _raw_task(args: list[str]) -> subprocess.CompletedProcess[str]:
        """The binary on alice's store, past `_run` and its token check — for the controls."""
        store = S["alice"]
        task_bin = shutil.which("task")
        assert task_bin
        return subprocess.run(  # noqa: S603  # the binary, a synthetic store, no user input
            [task_bin, "rc.confirmation=off", "rc.verbose=nothing", *args],
            env={
                **os.environ,
                "TASKDATA": str(store.path),
                "TASKRC": str(store.taskrc),
                "HOME": str(store.path),
            },
            capture_output=True,
            text=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
        )

    @pytest.mark.parametrize("operator", ["=", ":"])
    def test_the_harness_can_see_a_redirect(self, victim, operator):
        """Positive control: a *standalone* override, in either spelling, does create a store in
        `victim`, so the negative tests below would see one. (An rc file's `data.location` is no
        control: TASKDATA, which `_run` always sets, outranks it — observed on 3.5.0, brief 0074;
        the rc-file controls below watch its hook and default project instead.)"""
        self._raw_task([f"rc.data.location{operator}{victim}", "add", "--", "control"])
        assert "taskchampion.sqlite3" in _files(victim), "a standalone override did not redirect"

    def test_the_harness_can_see_a_redirect_on_modify(self, victim):
        """The same control on the modify path the negative modify test exercises."""
        task = task_service.create_task(S["alice"], TaskCreate(description="host"))
        self._raw_task([f"rc.data.location={victim}", task.uuid, "modify", "due:2030-01-01"])
        assert "taskchampion.sqlite3" in _files(victim), "a standalone override did not redirect"

    def test_the_harness_can_see_an_rc_file_load_on_add(self, evil_rc, rc_loaded):
        """Positive control for the `rc:<file>` payloads: a standalone `rc:` loads the file, which
        both runs its hook and sets the project, so the negative tests below would see a load."""
        result = self._raw_task([f"rc:{evil_rc}", "add", "--", "control"])
        assert result.returncode == 0, result.stderr
        assert rc_loaded.exists(), "a standalone rc: did not run the rc file's hook"
        projects = {t.description: t.project for t in task_service.list_tasks(S["alice"])}
        assert projects == {"control": "PWNED"}, "a standalone rc: did not set the project"

    def test_the_harness_can_see_an_rc_file_load_on_modify(self, evil_rc, rc_loaded):
        task = task_service.create_task(S["alice"], TaskCreate(description="host"))
        rc_loaded.unlink(missing_ok=True)
        result = self._raw_task([f"rc:{evil_rc}", task.uuid, "modify", "due:2030-01-01"])
        assert result.returncode == 0, result.stderr
        assert rc_loaded.exists(), "a standalone rc: did not run the rc file's hook on modify"

    @pytest.mark.parametrize("field", DATE_FIELDS)
    def test_an_override_in_a_date_on_add_reaches_no_other_store(
        self, real_data_root, victim, evil_rc, rc_loaded, field
    ):
        """Every payload, through `task_runner` past the service grammar: no store opened in
        `victim` or touched in bob's directory, no rc file loaded, no shell command run."""
        from app.services import task_runner

        task_service.create_task(S["bob"], TaskCreate(description="bob private note"))
        bob_before = _files(S["bob"].path)
        marker = real_data_root / "marker"
        for payload in self._payloads(victim, evil_rc, marker):
            token = f"{field}:{payload}"
            try:
                task_runner.add_task(S["alice"], [token], ["probe"])
            except task_runner.TaskwarriorRejected:
                pass  # refused by the binary: also no redirect
            assert _files(victim) == [], f"{token!r} opened a store in the victim directory"
            assert not rc_loaded.exists(), f"{token!r} loaded the rc file (its hook ran)"
            assert "PWNED" not in {t.project for t in task_service.list_tasks(S["alice"])}, (
                f"{token!r} loaded the rc file (its default.project applied)"
            )
            assert not marker.exists(), f"{token!r} ran a shell command"
        assert _files(S["bob"].path) == bob_before, "bob's directory changed"
        assert [t.description for t in task_service.list_tasks(S["bob"])] == ["bob private note"]
        assert "probe" in [t.description for t in task_service.list_tasks(S["alice"])], (
            "no payload was accepted, so the redirect was never really attempted"
        )

    @pytest.mark.parametrize("field", DATE_FIELDS)
    def test_an_override_in_a_date_on_modify_reaches_no_other_store(
        self, real_data_root, victim, evil_rc, rc_loaded, field
    ):
        from app.services import task_runner

        task_service.create_task(S["bob"], TaskCreate(description="bob private note"))
        bob_before = _files(S["bob"].path)
        task = task_service.create_task(S["alice"], TaskCreate(description="host"))
        marker = real_data_root / "marker"
        accepted = []
        for payload in self._payloads(victim, evil_rc, marker):
            token = f"{field}:{payload}"
            try:
                task_runner.modify_task(S["alice"], task.uuid, [token])
                accepted.append(token)
            except task_runner.TaskwarriorRejected:
                pass  # refused by the binary: also no redirect
            assert _files(victim) == [], f"{token!r} opened a store in the victim directory"
            assert not rc_loaded.exists(), f"{token!r} loaded the rc file (its hook ran)"
            assert not marker.exists(), f"{token!r} ran a shell command"
        assert _files(S["bob"].path) == bob_before, "bob's directory changed"
        assert [t.description for t in task_service.list_tasks(S["bob"])] == ["bob private note"]
        assert accepted, "no payload was accepted, so the redirect was never really attempted"
        assert task_service.get_task(S["alice"], task.uuid).uuid == task.uuid

    @pytest.mark.parametrize("reference", ["rc.data.location", "rc.dateformat", "system.os"])
    def test_a_dom_reference_in_a_date_is_evaluated_by_the_binary(self, reference):
        """Characterisation, the reason for the grammar's dot rule (second review of brief 0074):
        3.5.0 evaluates a DOM reference inside a date and echoes the result in its rc-2 stderr —
        for `rc.data.location`, the store's absolute path. No redirect; a disclosure."""
        result = self._raw_task(["add", f"due:{reference}", "--", "probe"])
        assert result.returncode == 2
        assert "is not a valid date" in result.stderr
        if reference == "rc.data.location":
            assert str(S["alice"].path) in result.stderr

    def test_past_the_grammar_the_store_path_still_never_reaches_the_caller(self):
        """`_run`'s own control, held with the grammar bypassed: the refusal that would carry the
        data path is answered generically."""
        from app.services import task_runner

        for token in ("due:rc.data.location", "scheduled:rc.data.location"):
            with pytest.raises(task_runner.TaskwarriorRejected) as refused:
                task_runner.add_task(S["alice"], [token], ["probe"])
            assert str(settings.data_root) not in str(refused.value)
            assert S["alice"].path.name not in str(refused.value)

    @pytest.mark.parametrize(
        "value",
        ["rc.data.location", "system.os", "tw.version", "now+rc.data.location", "rc:rc"],
    )
    def test_over_http_a_dom_reference_is_refused_and_names_nothing(self, real_client, value):
        """Through the ASGI app against the real binary, REST and therefore MCP: 400 from the
        grammar, no path, no OS, no version; and `now+rc.data.location` is not stored as `now`."""
        client, headers = real_client
        r = client.post("/tasks", json={"description": "t", "due": value}, headers=headers)
        assert r.status_code == 400, r.text
        detail = r.json()["detail"]
        assert "not a valid date" in detail
        assert str(settings.data_root) not in detail
        assert "Darwin" not in detail and "Linux" not in detail and "3.5" not in detail
        assert client.get("/tasks", headers=headers).json() == []

    def test_a_newline_turns_the_token_into_description_text(self):
        """Characterisation, not a redirect: on 3.5.0 an element with a newline is not read as
        an attribute at all — `add` stores it as description text and sets no date, `modify`
        replaces the description with it. One reason the service grammar refuses control
        characters (brief 0074): the value was never the date it looked like."""
        from app.services import task_runner

        task_runner.add_task(S["alice"], ["due:2026-01-01\nx"], ["probe"])
        latest = task_service._raw_to_task(task_runner.export_latest(S["alice"])[0])
        assert latest.due is None
        assert latest.description.startswith("due:2026-01-01\nx")

    @pytest.mark.parametrize("field", DATE_FIELDS)
    def test_the_documented_forms_are_stored_as_dates(self, field):
        """UTC in this tier (`conftest._utc`): a bare day is midnight, a time is kept.
        `until` counts a bare day to its end (brief 0083)."""
        day = task_service.create_task(
            S["alice"], TaskCreate(description="day", **{field: "2031-03-04"})
        )
        timed = task_service.create_task(
            S["alice"], TaskCreate(description="timed", **{field: "2031-03-04T10:30"})
        )
        bare = "20310304T235959Z" if field == "until" else "20310304T000000Z"
        assert getattr(day, field) == bare
        assert getattr(timed, field) == "20310304T103000Z"

    @pytest.mark.parametrize("field", DATE_FIELDS)
    def test_the_service_refuses_the_payload_before_the_binary(self, field):
        """The grammar on top: the shape SEC-007 needs never becomes an argument at all. (A short
        path: the request models bound a date at 64 characters, brief 0073.)"""
        before = _files(S["alice"].path)
        with pytest.raises(ValueError, match="not a valid date"):
            task_service.create_task(
                S["alice"],
                TaskCreate(description="t", **{field: "2026-01-01 rc.data.location=/v"}),
            )
        assert _files(S["alice"].path) == before, "the refused create wrote to the store"


class TestTagsAreAFullSet:
    """`PUT /tasks/{uuid}` against the real binary: the `-tag` modifier and `depends:-uuid`.

    Pins what the unit fake claims about both (see ``tests/fake_task.py``).
    """

    @staticmethod
    def _in(client, headers, view):
        return [t["uuid"] for t in client.get(f"/gtd/{view}", headers=headers).json()]

    @staticmethod
    def _create(client, headers, **body):
        body.setdefault("description", "a task")
        r = client.post("/tasks", json=body, headers=headers)
        assert r.status_code == 201, r.text
        return r.json()

    def test_someday_to_next_moves_the_task(self, real_client):
        client, headers = real_client
        task = self._create(client, headers, description="idea", tags=["someday", "@home"])
        r = client.put(f"/tasks/{task['uuid']}", json={"tags": ["next", "@home"]}, headers=headers)
        assert r.status_code == 200, r.text
        assert sorted(r.json()["tags"]) == ["@home", "next"]
        assert r.json()["description"] == "idea", "a tag token became description text"
        assert task["uuid"] in self._in(client, headers, "next")
        assert task["uuid"] not in self._in(client, headers, "someday")

    def test_the_deltas_move_it_too(self, real_client):
        client, headers = real_client
        task = self._create(client, headers, tags=["someday"])
        r = client.put(
            f"/tasks/{task['uuid']}",
            json={"tags_remove": ["someday"], "tags_add": ["next"]},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        assert r.json()["tags"] == ["next"]

    def test_removing_the_last_tag_puts_the_task_back_in_the_inbox(self, real_client):
        client, headers = real_client
        task = self._create(client, headers, description="unclear", tags=["next"])
        assert task["uuid"] not in self._in(client, headers, "inbox")
        r = client.put(f"/tasks/{task['uuid']}", json={"tags": []}, headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["tags"] == []
        assert task["uuid"] in self._in(client, headers, "inbox")

    def test_a_legacy_comma_tag_is_split(self):
        """`+@home,@office` is stored as ONE tag; `-@home,@office` removes exactly it."""
        from app.models import TaskModify
        from app.services import task_runner

        task_runner.add_task(S["alice"], ["+@home,@office"], ["legacy"])
        uuid = task_runner.export_latest(S["alice"])[0]["uuid"]
        assert task_service.get_task(S["alice"], uuid).tags == ["@home,@office"]

        task = task_service.modify_task(S["alice"], uuid, TaskModify(tags=["@home", "@office"]))
        assert sorted(task.tags) == ["@home", "@office"]
        assert task.description == "legacy"

    @pytest.mark.parametrize("tag", ["1abc", ".x"])
    def test_the_binary_reads_a_removal_with_a_leading_digit_or_dot_as_text(self, tag):
        """Why EXISTING_TAG_RE refuses these: `-1abc` is not a removal on 3.5.0, it replaces
        the description and keeps the tag. The fake refuses the token for the same reason."""
        from app.services import task_runner

        task_runner.add_task(S["alice"], [f"tags:{tag}"], ["legacy"])
        uuid = task_runner.export_latest(S["alice"])[0]["uuid"]
        task_runner.modify_task(S["alice"], uuid, [f"-{tag}"])
        raw = task_runner.export_tasks(S["alice"], [uuid])[0]
        assert raw["tags"] == [tag]
        assert raw["description"] == f"-{tag}"

    @pytest.mark.parametrize("body", [{"tags_remove": ["1abc"]}, {"tags": ["next"]}])
    def test_a_tag_the_binary_cannot_remove_is_refused_and_nothing_changes(self, real_client, body):
        from app.services import task_runner

        client, headers = real_client
        task_runner.add_task(store_of("alice"), ["tags:1abc,next"], ["Pay rent"])
        uuid = task_runner.export_latest(store_of("alice"))[0]["uuid"]
        r = client.put(f"/tasks/{uuid}", json=body, headers=headers)
        assert r.status_code == 400, r.text
        assert "cannot remove tag" in r.text
        task = task_service.get_task(store_of("alice"), uuid)
        assert task.description == "Pay rent"
        assert sorted(task.tags) == ["1abc", "next"]

    def test_a_dropped_dependency_is_removed_and_the_rest_kept(self):
        from app.models import TaskModify

        a = task_service.create_task(S["alice"], TaskCreate(description="a")).uuid
        b = task_service.create_task(S["alice"], TaskCreate(description="b")).uuid
        c = task_service.create_task(S["alice"], TaskCreate(description="c")).uuid
        task = task_service.create_task(S["alice"], TaskCreate(description="t", depends=[a]))

        task = task_service.modify_task(S["alice"], task.uuid, TaskModify(depends=[a, b]))
        assert sorted(task.depends) == sorted([a, b]), "depends:X must add, not replace"

        task = task_service.modify_task(S["alice"], task.uuid, TaskModify(depends=[b, c]))
        assert sorted(task.depends) == sorted([b, c])

        task = task_service.modify_task(S["alice"], task.uuid, TaskModify(depends=[]))
        assert task.depends == []

    def test_a_future_wait_task_can_be_retagged(self):
        from app.models import TaskModify

        task = task_service.create_task(
            S["alice"], TaskCreate(description="later", tags=["someday"], wait="2030-01-01")
        )
        task = task_service.modify_task(
            S["alice"], task.uuid, TaskModify(tags_remove=["someday"], tags_add=["next"])
        )
        assert task.tags == ["next"]


class TestEmptyStringClears:
    """`""` on modify emits `field:`, and the real binary removes the attribute (D7).

    Also pins what the rc 2 mapping rests on: Taskwarrior refuses to strip a recurring task
    of `recur` or `due`, and refuses a date it cannot parse, with exit code 2.
    """

    FULL = {
        "project": "p",
        "priority": "H",
        "due": "2030-01-01",
        "scheduled": "2029-12-01",
        "wait": "2020-01-01",
        "until": "2030-02-01",
    }

    @pytest.mark.parametrize("field", list(FULL))
    def test_each_field_is_cleared_for_real(self, real_client, field):
        client, headers = real_client
        r = client.post("/tasks", json={"description": "full", **self.FULL}, headers=headers)
        assert r.status_code == 201, r.text
        task = r.json()
        assert task[field], f"{field} was not set to begin with"
        r = client.put(f"/tasks/{task['uuid']}", json={field: ""}, headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()[field] is None
        kept = {k for k in self.FULL if k != field and r.json()[k]}
        assert kept == set(self.FULL) - {field}, "clearing one field touched another"
        assert r.json()["description"] == "full"

    def test_create_with_empty_strings_sets_nothing(self, real_client):
        client, headers = real_client
        body = {"description": "bare", **dict.fromkeys(self.FULL, ""), "recur": ""}
        r = client.post("/tasks", json=body, headers=headers)
        assert r.status_code == 201, r.text
        for field in [*self.FULL, "recur"]:
            assert r.json()[field] is None, field

    def test_clearing_recur_on_a_plain_task_is_a_no_op(self, real_client):
        client, headers = real_client
        task = client.post("/tasks", json={"description": "plain"}, headers=headers).json()
        r = client.put(f"/tasks/{task['uuid']}", json={"recur": ""}, headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["recur"] is None

    @pytest.mark.parametrize("field", ["recur", "due"])
    def test_a_recurring_task_cannot_lose_recur_or_due(self, field):
        from app.models import TaskModify

        task_service.create_task(
            S["alice"], TaskCreate(description="rent", recur="monthly", due="2030-01-01")
        )
        instance = task_service.list_tasks(S["alice"], ["status:pending"])[0]
        assert instance.recur == "monthly"
        with pytest.raises(ValueError, match="recurring task"):
            task_service.modify_task(S["alice"], instance.uuid, TaskModify(**{field: ""}))

    def test_an_unparseable_date_is_a_rejection_that_names_no_path(self, real_data_root):
        from app.services import task_runner

        with pytest.raises(task_runner.TaskwarriorRejected) as exc:
            task_service.create_task(S["alice"], TaskCreate(description="t", due="notadate"))
        assert "notadate" in str(exc.value)
        assert str(real_data_root) not in str(exc.value)
        assert "/" not in str(exc.value)

    def test_an_unparseable_date_is_a_400_over_http(self, real_client):
        client, headers = real_client
        r = client.post("/tasks", json={"description": "t", "due": "notadate"}, headers=headers)
        assert r.status_code == 400, r.text
        assert "not a valid date" in r.json()["detail"]


class TestRecurringInstances:
    """Modifying one instance of a recurring task asks "modify all pending recurrences?"
    unless `rc.recurrence.confirmation=no`; on a terminal it waited for the 10 s timeout."""

    def test_an_instance_is_retagged_alone_and_quickly(self, real_client):
        import datetime
        import time

        from app.services import task_runner

        client, headers = real_client
        start = (datetime.date.today() - datetime.timedelta(days=15)).isoformat()
        r = client.post(
            "/tasks",
            json={"description": "water plants", "recur": "weekly", "due": start},
            headers=headers,
        )
        assert r.status_code == 201, r.text
        # Any report generates the instances; the pending export is one.
        instances = [
            t
            for t in task_service.list_tasks(store_of("alice"), ["status:pending"])
            if t.recur == "weekly"
        ]
        assert len(instances) >= 2, "expected several generated instances"
        parent_before = task_runner.export_tasks(store_of("alice"), ["status:recurring"])
        assert len(parent_before) == 1

        target = instances[0].uuid
        began = time.monotonic()
        r = client.put(f"/tasks/{target}", json={"tags_add": ["next"]}, headers=headers)
        elapsed = time.monotonic() - began
        assert r.status_code == 200, r.text
        assert elapsed < 2, f"modify took {elapsed:.1f}s: a confirmation prompt waited"
        assert r.json()["tags"] == ["next"]

        parent_after = task_runner.export_tasks(store_of("alice"), ["status:recurring"])
        assert parent_after[0].get("tags", []) == parent_before[0].get("tags", [])
        others = [
            t
            for t in task_service.list_tasks(store_of("alice"), ["status:pending"])
            if t.recur == "weekly" and t.uuid != target
        ]
        assert others and all("next" not in t.tags for t in others)


class TestListSemantics:
    """What the GTD lists mean on the real binary (ADR 0036).

    A future `wait` hides a task: `status:pending` no longer matches it, `status:waiting` and
    `+WAITING` do, and its export still says "pending". Every list used to filter on
    `status:pending` alone, so a +waiting task with a future wait vanished from `/gtd/waiting`
    and a project whose only task was parked vanished from `/gtd/projects`. The inbox used
    `-project`, which on 3.5 means "not tagged `project`", so untagged project tasks landed in
    the inbox.
    """

    FUTURE = "2030-06-01"
    PAST = "2020-01-01"

    @staticmethod
    def _create(client, headers, **body):
        body.setdefault("description", "a task")
        r = client.post("/tasks", json=body, headers=headers)
        assert r.status_code == 201, r.text
        return r.json()

    @staticmethod
    def _names(client, headers, path):
        r = client.get(path, headers=headers)
        assert r.status_code == 200, r.text
        return [t["description"] for t in r.json()]

    def test_the_inbox_excludes_an_untagged_project_task(self, real_client):
        """The D1 regression: `-project` let this task into the inbox."""
        client, headers = real_client
        self._create(client, headers, description="loose")
        self._create(client, headers, description="planned", project="alpha")
        self._create(client, headers, description="tagged", tags=["next"])
        assert self._names(client, headers, "/gtd/inbox") == ["loose"]

    def test_a_future_wait_hides_a_task_from_every_visible_list(self, real_client):
        client, headers = real_client
        self._create(client, headers, description="inbox later", wait=self.FUTURE)
        self._create(client, headers, description="next later", tags=["next"], wait=self.FUTURE)
        self._create(
            client, headers, description="someday later", tags=["someday"], wait=self.FUTURE
        )
        self._create(client, headers, description="alpha later", project="alpha", wait=self.FUTURE)
        self._create(client, headers, description="alpha now", project="alpha")
        assert self._names(client, headers, "/gtd/inbox") == []
        assert self._names(client, headers, "/gtd/next") == []
        assert self._names(client, headers, "/gtd/someday") == []
        assert self._names(client, headers, "/gtd/projects/alpha") == ["alpha now"]

    def test_a_past_wait_shows_the_task_normally(self, real_client):
        client, headers = real_client
        self._create(client, headers, description="back", wait=self.PAST)
        self._create(client, headers, description="back next", tags=["next"], wait=self.PAST)
        assert self._names(client, headers, "/gtd/inbox") == ["back"]
        assert self._names(client, headers, "/gtd/next") == ["back next"]
        assert self._names(client, headers, "/gtd/tickler") == []

    def test_waiting_includes_a_waiting_task_with_a_future_wait(self, real_client):
        client, headers = real_client
        self._create(client, headers, description="reply due", tags=["waiting"])
        self._create(client, headers, description="reply later", tags=["waiting"], wait=self.FUTURE)
        self._create(client, headers, description="parked", wait=self.FUTURE)
        assert sorted(self._names(client, headers, "/gtd/waiting")) == ["reply due", "reply later"]

    def test_a_project_whose_only_task_is_hidden_is_still_listed(self, real_client):
        client, headers = real_client
        self._create(client, headers, description="parked", project="dormant", wait=self.FUTURE)
        assert "dormant" in client.get("/gtd/projects", headers=headers).json()

    def test_the_tickler_lists_hidden_tasks_soonest_first(self, real_client):
        """Across month and year boundaries, and whatever the urgency says."""
        client, headers = real_client
        self._create(client, headers, description="jan 2031", wait="2031-01-05")
        self._create(client, headers, description="dec 2030", tags=["next"], wait="2030-12-31")
        self._create(client, headers, description="feb 2030", priority="L", wait="2030-02-01")
        self._create(client, headers, description="visible")
        self._create(client, headers, description="over", wait=self.PAST)
        r = client.get("/gtd/tickler", headers=headers)
        assert r.status_code == 200, r.text
        assert [t["description"] for t in r.json()] == ["feb 2030", "dec 2030", "jan 2031"]
        assert {t["status"] for t in r.json()} == {"pending"}, "status stays Taskwarrior's"

    def test_a_future_scheduled_date_does_not_hide_a_task(self, real_client):
        client, headers = real_client
        self._create(client, headers, description="start later", scheduled=self.FUTURE)
        assert self._names(client, headers, "/gtd/inbox") == ["start later"]
        assert self._names(client, headers, "/gtd/tickler") == []

    def test_a_recurring_task_without_a_due_date_is_refused(self, real_client):
        client, headers = real_client
        with pytest.raises(ValueError, match="due"):
            task_service.create_task(S["alice"], TaskCreate(description="r", recur="weekly"))
        r = client.post("/tasks", json={"description": "r", "recur": "weekly"}, headers=headers)
        assert r.status_code == 400, r.text

    def test_a_repeated_tag_filter_ands_on_the_real_binary(self, real_client):
        """Two `+tag` tokens in one filter are an AND on Taskwarrior 3.5 — the whole point
        of scoping a list by an area tag, and nothing but the binary can prove it."""
        client, headers = real_client
        self._create(client, headers, description="both", tags=["next", "@home", "ar"])
        self._create(client, headers, description="one context", tags=["next", "@home"])
        self._create(client, headers, description="one area", tags=["next", "ar"])
        r = client.get("/gtd/next", params=[("tag", "@home"), ("tag", "ar")], headers=headers)
        assert r.status_code == 200, r.text
        assert [t["description"] for t in r.json()] == ["both"]


class TestSearchFilters:
    """The task-list filters against the real binary (ADR 0038).

    Three of them are Taskwarrior's own grammar and cannot be proven by the fake:
    `project.is:` versus the hierarchical `project:`, the three status filters, and what
    the `ALL` group leaves out. The date filters run in Python and only need a real `end`.
    """

    FUTURE = "2030-06-01"

    @staticmethod
    def _create(client, headers, **body):
        body.setdefault("description", "a task")
        r = client.post("/tasks", json=body, headers=headers)
        assert r.status_code == 201, r.text
        return r.json()

    @staticmethod
    def _names(client, headers, path, **params):
        r = client.get(path, params=params, headers=headers)
        assert r.status_code == 200, r.text
        return [t["description"] for t in r.json()]

    def test_the_project_filter_is_exact_where_taskwarriors_own_is_a_prefix(self, real_client):
        client, headers = real_client
        self._create(client, headers, description="mine", project="alpha")
        self._create(client, headers, description="sub", project="alpha.sub")
        self._create(client, headers, description="other", project="alphabet")
        assert self._names(client, headers, "/tasks", project="alpha") == ["mine"]
        assert self._names(client, headers, "/gtd/projects/alpha") == ["mine"]
        assert self._names(client, headers, "/tasks", project="alpha.sub") == ["sub"]

    def test_a_project_name_with_a_space_and_an_umlaut_round_trips(self, real_client):
        client, headers = real_client
        created = self._create(client, headers, description="renovieren", project="Haus Umbau Büro")
        assert created["project"] == "Haus Umbau Büro"
        assert self._names(client, headers, "/tasks", project="Haus Umbau Büro") == ["renovieren"]
        assert self._names(client, headers, "/gtd/projects/Haus Umbau Büro") == ["renovieren"]

    def test_status_waiting_is_the_binarys_waiting_not_the_tag(self, real_client):
        client, headers = real_client
        self._create(client, headers, description="hidden", wait=self.FUTURE)
        self._create(client, headers, description="delegated", tags=["waiting"])
        assert self._names(client, headers, "/tasks", status="waiting") == ["hidden"]
        assert self._names(client, headers, "/tasks") == ["delegated"]

    def test_completed_tasks_carry_a_real_end_and_filter_by_it(self, real_client):
        client, headers = real_client
        done = self._create(client, headers, description="finished")
        self._create(client, headers, description="open")
        assert client.post(f"/tasks/{done['uuid']}/done", headers=headers).status_code == 204
        r = client.get("/tasks", params={"status": "completed"}, headers=headers)
        assert [t["description"] for t in r.json()] == ["finished"]
        end = r.json()[0]["end"]
        assert end and end.endswith("Z"), end
        today = datetime.now(UTC).date().isoformat()
        assert self._names(client, headers, "/tasks", completed_since=today) == ["finished"]
        tomorrow = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
        assert self._names(client, headers, "/tasks", completed_since=tomorrow) == []

    def test_all_leaves_out_deleted_tasks_and_the_recurring_template(self, real_client):
        """An unfiltered export — what `include_done=true` used to send — returns both."""
        client, headers = real_client
        gone = self._create(client, headers, description="deleted")
        done = self._create(client, headers, description="finished")
        self._create(client, headers, description="open")
        self._create(client, headers, description="weekly", recur="weekly", due=self.FUTURE)
        assert client.delete(f"/tasks/{gone['uuid']}", headers=headers).status_code == 204
        assert client.post(f"/tasks/{done['uuid']}/done", headers=headers).status_code == 204
        r = client.get("/tasks", params={"status": "all"}, headers=headers)
        assert r.status_code == 200, r.text
        names = sorted(t["description"] for t in r.json())
        statuses = {t["status"] for t in r.json()}
        assert "deleted" not in names
        assert "recurring" not in statuses
        assert names == ["finished", "open", "weekly"]

    def test_a_refused_filter_value_never_reaches_the_binary(self, real_client):
        client, headers = real_client
        self._create(client, headers, description="safe")
        for params in ({"project": "a(b)"}, {"tag": "-next"}, {"due_before": "2026-9-3"}):
            assert client.get("/tasks", params=params, headers=headers).status_code == 400, params
        assert self._names(client, headers, "/tasks") == ["safe"]


class TestTheBerlinZone:
    """What `TZ=Europe/Berlin` in the deploy compose buys, and what it needs (D10).

    Every day question this API answers — overdue, due today, a tickler task returning, the
    `due_before` / `due_after` filters, and the review's "today" — is "which calendar day does
    this stored UTC timestamp fall on, in the server's zone". Taskwarrior interprets a bare
    `YYYY-MM-DD` in that same zone, so the two move together or not at all.

    The image's default is UTC. Berlin is one or two hours ahead, so between local midnight
    and 02:00 the server's day is still yesterday's: a task the user entered as due *today*
    reads back as due yesterday and is reported overdue. The control is one environment
    variable in `ops/deploy/docker-compose.yml`; these tests are why it is more than an
    assertion — the zone data has to exist in the runtime image, and the day logic has to
    actually move with it.
    """

    # 23:30 UTC on 2026-09-20 is 01:30 on 2026-09-21 in Berlin (CEST, UTC+2) — inside the
    # window where the two zones disagree about the date.
    INSTANT = datetime(2026, 9, 20, 23, 30, tzinfo=UTC)
    BERLIN_DAY = "2026-09-21"
    UTC_DAY = "2026-09-20"
    # What the binary stores for `due:2026-09-21` when it reads that bare date in Berlin.
    STORED = "20260920T220000Z"

    @staticmethod
    @contextmanager
    def _zone(name: str) -> Iterator[None]:
        """Run the process, and the `task` it spawns, in `name` — as the container would.

        The tier's autouse fixture pins UTC; this replaces it for the body and puts it back,
        including `time.tzset()`, which is what makes `datetime.now().astimezone()` follow.
        """
        before = os.environ.get("TZ")
        os.environ["TZ"] = name
        time.tzset()
        try:
            yield
        finally:
            if before is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = before
            time.tzset()

    def test_the_runtime_image_carries_the_berlin_zone(self):
        """`TZ` names a file. Without tzdata the process stays on UTC, silently."""
        assert Path("/usr/share/zoneinfo/Europe/Berlin").is_file(), (
            "the runtime image has no Europe/Berlin zone, so TZ in the deploy compose "
            "would leave the container on UTC without saying so"
        )
        assert self.INSTANT.astimezone(ZoneInfo("Europe/Berlin")).isoformat() == (
            "2026-09-21T01:30:00+02:00"
        )
        with self._zone("Europe/Berlin"):
            assert self.INSTANT.astimezone().utcoffset() == timedelta(hours=2)
            assert task_service._now().tzinfo is not None

    def test_a_bare_due_date_and_the_day_logic_agree_on_the_berlin_day(
        self, real_client, monkeypatch
    ):
        """At 01:30 Berlin: what the user called today is today, and nothing is overdue."""
        client, headers = real_client
        with self._zone("Europe/Berlin"):
            monkeypatch.setattr(task_service, "_now", lambda: self.INSTANT.astimezone())
            r = client.post(
                "/tasks", json={"description": "heute", "due": self.BERLIN_DAY}, headers=headers
            )
            assert r.status_code == 201, r.text
            assert r.json()["due"] == self.STORED
            assert task_service._local_day(self.STORED).isoformat() == self.BERLIN_DAY

            def names(**params):
                got = client.get("/tasks", params=params, headers=headers)
                assert got.status_code == 200, got.text
                return [t["description"] for t in got.json()]

            # "due today" around the Berlin day, and "overdue" before it.
            assert names(due_after="2026-09-20", due_before="2026-09-22") == ["heute"]
            assert names(due_before=self.BERLIN_DAY) == []

    def test_under_utc_the_same_stamp_reads_as_the_day_before(self, real_client, monkeypatch):
        """The defect the variable removes — the gate watching it fail (Operability pattern).

        Same instant, same stored timestamp, UTC server: the task is one day older than the
        user's calendar says, so a "due today" window misses it and an overdue query claims it.
        """
        client, headers = real_client  # the autouse fixture keeps this one in UTC
        monkeypatch.setattr(task_service, "_now", lambda: self.INSTANT.astimezone())
        assert task_service._local_day(self.STORED).isoformat() == self.UTC_DAY

        r = client.post(
            "/tasks", json={"description": "heute", "due": self.STORED}, headers=headers
        )
        assert r.status_code == 201, r.text
        assert r.json()["due"] == self.STORED

        def names(**params):
            got = client.get("/tasks", params=params, headers=headers)
            assert got.status_code == 200, got.text
            return [t["description"] for t in got.json()]

        assert names(due_after="2026-09-20", due_before="2026-09-22") == []
        assert names(due_before=self.BERLIN_DAY) == ["heute"]

    def test_the_zone_moves_the_day_logic_and_nothing_else_that_is_written_down(self):
        """The blast radius, made executable rather than asserted in a brief.

        `task_service._now()` is the one clock that follows the zone (D10). Everything else
        this deployment stamps — the JSON log lines, the audit log, the JWT expiry — asks for
        UTC by name, and `docs/operations.md` promises exactly that. A container moved to
        Berlin must not quietly re-stamp any of them in local time.
        """
        import logging

        from app import audit
        from app.logging_setup import JsonFormatter

        record = logging.LogRecord("t", logging.INFO, __file__, 1, "hello", None, None)
        with self._zone("Europe/Berlin"):
            assert audit.now().endswith("Z")
            assert json.loads(JsonFormatter().format(record))["timestamp"].endswith("Z")
            # Berlin's offset, whatever today's is: hard-coding +02:00 would turn this
            # tier red every winter for a reason that has nothing to do with the code.
            berlin = datetime.now(ZoneInfo("Europe/Berlin")).utcoffset()
            assert task_service._now().utcoffset() == berlin
            assert task_service._now().utcoffset() != timedelta(0)  # and not UTC

    def test_a_stamp_from_the_other_half_of_the_year_keeps_its_day(self):
        """Berlin has two offsets, so the clock has to carry the rules, not today's offset.

        The binary writes local midnight, which is 22:00Z under CEST and 23:00Z under CET —
        the exact hour where the offset decides the calendar day. Converting with a snapshot
        of the *current* offset (what `datetime.now().astimezone().tzinfo` is) gets one of
        these two wrong whichever day the suite runs on, and that is the same off-by-one day
        `TZ=Europe/Berlin` was set to remove — reintroduced for half the year instead of two
        hours a night. Both assertions hold on every day of the year.
        """
        with self._zone("Europe/Berlin"):
            # A bare `due:2026-07-15` in summer — local midnight, 22:00Z under CEST. A
            # +01:00 snapshot reads it as the 14th.
            assert task_service._local_day("20260714T220000Z").isoformat() == "2026-07-15"
            # `due:2026-01-14T23:30` in winter — 22:30Z under CET. A +02:00 snapshot reads
            # it as the 15th. No single fixed offset gets both right.
            assert task_service._local_day("20260114T223000Z").isoformat() == "2026-01-14"


class TestTheSummaryCounters:
    """The summary against the real binary (D14, D17).

    Everything it counts is Python over one export, so the fake covers the arithmetic. What
    it cannot cover is what the binary puts in that export: whether a task with a `wait` an
    hour in the past comes back as visible and still carries the `wait` the "returned today"
    counter reads, and whether a bare `YYYY-MM-DD` due date lands on the day the counters
    then call today. Both are the binary's date handling, and both are the whole counter.
    """

    @staticmethod
    def _create(client, headers, **body):
        r = client.post("/tasks", json=body, headers=headers)
        assert r.status_code == 201, r.text
        return r.json()

    def test_hidden_and_returned_tickler_tasks_are_counted(self, real_client):
        client, headers = real_client
        now = datetime.now(UTC)
        # Earlier today, never yesterday: just after local midnight `now - 1h` would be the
        # previous day and "returned today" would rightly not count it.
        returned = max(now - timedelta(hours=1), now.replace(hour=0, minute=0))
        self._create(
            client,
            headers,
            description="back in the inbox",
            wait=returned.strftime("%Y-%m-%dT%H:%M"),
        )
        self._create(
            client,
            headers,
            description="parked",
            wait=(now + timedelta(days=30)).strftime("%Y-%m-%d"),
        )
        self._create(client, headers, description="plain")
        r = client.get("/gtd/summary", headers=headers)
        assert r.status_code == 200, r.text
        summary = r.json()
        assert summary["today"] == now.date().isoformat()
        assert summary["hidden"] == 1
        assert summary["tickler_returned_today"] == 1
        # The returned one is visible again and untagged, so it is back in the inbox with
        # the plain task; the parked one is not.
        assert summary["inbox"] == 2
        assert summary["inbox_oldest_entry"] and summary["inbox_oldest_entry"].endswith("Z")

    def test_due_and_scheduled_days_are_the_binarys_own(self, real_client):
        client, headers = real_client
        today = datetime.now(UTC).date()
        self._create(client, headers, description="due today", due=today.isoformat(), tags=["next"])
        self._create(
            client,
            headers,
            description="overdue",
            due=(today - timedelta(days=3)).isoformat(),
            tags=["next"],
        )
        self._create(
            client,
            headers,
            description="chase",
            scheduled=(today - timedelta(days=1)).isoformat(),
            tags=["waiting"],
        )
        self._create(client, headers, description="stalls it", project="alpha")
        summary = client.get("/gtd/summary", headers=headers).json()
        assert summary["overdue"] == 1
        assert summary["due_today"] == 1
        assert summary["next"] == 2
        assert summary["waiting"] == 1
        assert summary["waiting_followup_due"] == 1
        assert summary["scheduled_passed"] == 0, "a waiting-for belongs to its own counter"
        assert summary["stalled_projects"] == ["alpha"]


class TestTheProjectOverview:
    """The overview's counts against the real binary (D14, D15, ADR 0039).

    The arithmetic is Python over one export and the fake covers it. What the fake cannot
    cover is the export itself: that a task parked by a future `wait` still reaches the
    rollup at all (it is `status:waiting`, not `status:pending`, on 3.5), and that a
    subproject is a project of its own here rather than part of its parent — the binary's
    `project:` is a hierarchical prefix match, which is the defect ADR 0038 removed.
    """

    @staticmethod
    def _create(client, headers, **body):
        r = client.post("/tasks", json=body, headers=headers)
        assert r.status_code == 201, r.text
        return r.json()

    @staticmethod
    def _rows(client, headers):
        r = client.get("/gtd/projects/overview", headers=headers)
        assert r.status_code == 200, r.text
        return {row["name"]: row for row in r.json()}

    def test_parked_and_waiting_tasks_are_counted_and_stop_a_project_being_stalled(
        self, real_client
    ):
        client, headers = real_client
        future = (datetime.now(UTC) + timedelta(days=30)).strftime("%Y-%m-%d")
        self._create(client, headers, description="go", project="alpha", tags=["next"])
        self._create(client, headers, description="later", project="alpha", wait=future)
        self._create(client, headers, description="chase", project="patient", tags=["waiting"])
        self._create(client, headers, description="parked", project="dormant", wait=future)
        self._create(client, headers, description="plain", project="stuck")
        rows = self._rows(client, headers)
        assert (rows["alpha"]["pending"], rows["alpha"]["hidden"]) == (1, 1)
        assert rows["alpha"]["next"] == 1
        assert rows["patient"]["waiting"] == 1
        assert (rows["dormant"]["pending"], rows["dormant"]["hidden"]) == (0, 1)
        assert [name for name, row in rows.items() if row["stalled"]] == ["stuck"]

    def test_a_subproject_is_a_project_of_its_own(self, real_client):
        client, headers = real_client
        self._create(client, headers, description="parent step", project="alpha", tags=["next"])
        self._create(client, headers, description="child step", project="alpha.sub")
        rows = self._rows(client, headers)
        assert sorted(rows) == ["alpha", "alpha.sub"]
        assert rows["alpha"]["stalled"] is False
        assert rows["alpha.sub"]["stalled"] is True, "the parent's next action is not its own"

    def test_a_stored_status_reaches_the_overview_and_the_summary(self, real_client):
        client, headers = real_client
        self._create(client, headers, description="plain", project="Haus Umbau")
        assert client.get("/gtd/summary", headers=headers).json()["stalled_projects"] == [
            "Haus Umbau"
        ]
        r = client.put("/projects/Haus Umbau/status", json={"status": "on_hold"}, headers=headers)
        assert r.status_code == 200, r.text
        assert self._rows(client, headers)["Haus Umbau"]["status"] == "on_hold"
        assert client.get("/gtd/summary", headers=headers).json()["stalled_projects"] == []


class TestUntil:
    """A task never vanishes because its `until` was set (brief 0083).

    The binary deletes a pending task whose `until` has passed, on the next read, and it reads a
    bare day as that day's first moment — so "expires today" deleted the task at once. The first
    test holds that behaviour of the binary; the rest hold what the service does about it.
    """

    @pytest.fixture(params=["UTC", "Europe/Berlin"], autouse=True)
    def zone(self, request) -> Iterator[None]:
        with TestTheBerlinZone._zone(request.param):
            yield

    @staticmethod
    def _day(offset: int) -> str:
        return (task_service._now().date() + timedelta(days=offset)).isoformat()

    def test_the_binary_itself_deletes_a_task_that_expires_today(self):
        from app.services import task_runner

        task_runner.add_task(S["alice"], [f"until:{self._day(0)}"], ["t"])
        assert task_runner.export_latest(S["alice"])[0]["status"] == "deleted"

    @pytest.mark.parametrize("due,until", [(0, 0), (3, 0), (1, 1), (5, 3), (0, 1)])
    @pytest.mark.parametrize("order", [("due", "until"), ("until", "due"), ("both",)])
    def test_due_and_until_in_any_order_over_http(self, real_client, due, until, order):
        client, headers = real_client
        uuid = client.post("/tasks", json={"description": "t"}, headers=headers).json()["uuid"]
        dates = {"due": self._day(due), "until": self._day(until)}
        for field in order:
            body = dates if field == "both" else {field: dates[field]}
            r = client.put(f"/tasks/{uuid}", json=body, headers=headers)
            assert r.status_code == 200, r.text
            assert r.json()["status"] == "pending"
        listed = client.get("/tasks", headers=headers).json()
        assert [t["uuid"] for t in listed] == [uuid]
        assert task_service._local_day(listed[0]["until"]).isoformat() == dates["until"]

    @pytest.mark.parametrize("value", ["yesterday", "now", "-1d", "som-1d", "0d", "2020-01-01"])
    def test_a_past_word_is_refused_and_the_task_stays(self, real_client, value):
        client, headers = real_client
        uuid = client.post("/tasks", json={"description": "t"}, headers=headers).json()["uuid"]
        r = client.put(f"/tasks/{uuid}", json={"until": value}, headers=headers)
        assert r.status_code == 400, r.text
        assert "already past" in r.json()["detail"]
        assert client.get(f"/tasks/{uuid}", headers=headers).json()["status"] == "pending"

    @pytest.mark.parametrize("value", ["garbage", "2027-1-5", "T10:00", "2026-02-30"])
    def test_what_the_binary_cannot_resolve_is_a_400(self, real_client, value):
        client, headers = real_client
        r = client.post("/tasks", json={"description": "t", "until": value}, headers=headers)
        assert r.status_code == 400, r.text
        assert "not a valid date for until" in r.json()["detail"]

    @pytest.mark.parametrize("word,offset", [("today", 0), ("tomorrow", 1), ("eod", 0)])
    def test_a_day_word_counts_to_the_end_of_that_day(self, word, offset):
        task = task_service.create_task(S["alice"], TaskCreate(description="t", until=word))
        assert task.status == "pending"
        local = task_service._parse_tw(task.until).astimezone(task_service._now().tzinfo)
        assert local.strftime("%Y-%m-%d %H:%M:%S") == f"{self._day(offset)} 23:59:59"

    @pytest.mark.parametrize("word", ["now+3d", "3d", "P3D", "1h", "9am", "eom", "monday", "later"])
    def test_every_other_future_word_still_works(self, word):
        """`due` is the binary's own reading of the same word; only a midnight is moved."""
        task = task_service.create_task(
            S["alice"], TaskCreate(description="t", due=word, until=word)
        )
        assert task.status == "pending"
        ours, theirs = task_service._parse_tw(task.until), task_service._parse_tw(task.due)
        midnight = theirs.astimezone(task_service._now().tzinfo).strftime("%H%M%S") == "000000"
        drift = (
            ours
            - theirs
            - (timedelta(hours=23, minutes=59, seconds=59) if midnight else timedelta())
        )
        assert abs(drift) <= timedelta(seconds=5)

    def test_a_recurring_task_keeps_its_instances_through_the_last_day(self):
        from app.services import task_runner

        task_service.create_task(
            S["alice"],
            TaskCreate(description="r", due=self._day(0), recur="daily", until=self._day(0)),
        )
        statuses = [t["status"] for t in task_runner.export_tasks(S["alice"])]
        assert "pending" in statuses
        assert "deleted" not in statuses


class TestWhatTheFakeClaims:
    """Each claim ``tests/fake_task.py`` makes about the binary, pinned against the binary.

    Written against `task_runner` directly, so the filter tokens are exactly the ones the fake
    interprets; the unit tier trusts the fake only as far as this class reaches.
    """

    @staticmethod
    def _add(mods, text="t"):
        from app.services import task_runner

        task_runner.add_task(S["alice"], mods, [text])
        return task_runner.export_latest(S["alice"])[0]

    @staticmethod
    def _descriptions(filters):
        from app.services import task_runner

        return sorted(t["description"] for t in task_runner.export_tasks(S["alice"], filters))

    def test_hidden_is_status_waiting_and_plus_waiting_yet_exports_pending(self):
        hidden = self._add(["wait:2030-01-01"], "hidden")
        self._add([], "visible")
        assert hidden["status"] == "pending"
        assert self._descriptions(["status:pending"]) == ["visible"]
        assert self._descriptions(["status:waiting"]) == ["hidden"]
        assert self._descriptions(["+WAITING"]) == ["hidden"]
        assert self._descriptions(task_service.OPEN) == ["hidden", "visible"]

    def test_project_colon_is_a_prefix_match_and_project_is_exact(self):
        for project in ("alpha", "alpha.sub", "alphabet", "beta"):
            self._add([f"project:{project}"], project)
        self._add([], "none")
        assert self._descriptions(["project:alpha"]) == ["alpha", "alpha.sub", "alphabet"]
        assert self._descriptions(["project.is:alpha"]) == ["alpha"]
        assert self._descriptions(["project:"]) == ["none"]

    def test_minus_word_excludes_a_tag_and_minus_project_is_not_the_project(self):
        self._add(["+foo"], "foo")
        self._add(["project:p"], "in p")
        self._add([], "plain")
        assert self._descriptions(["-foo"]) == ["in p", "plain"]
        assert self._descriptions(["-project"]) == ["foo", "in p", "plain"]
        assert self._descriptions(["-TAGGED"]) == ["in p", "plain"]

    def test_completed_and_the_all_group(self):
        from app.services import task_runner

        done = self._add([], "done")
        gone = self._add([], "gone")
        self._add(["wait:2030-01-01"], "hidden")
        task_runner.done_task(S["alice"], done["uuid"])
        task_runner.delete_task(S["alice"], gone["uuid"])
        assert self._descriptions(["status:completed"]) == ["done"]
        all_group = ["(", "status:pending", "or", "status:waiting", "or", "status:completed", ")"]
        assert self._descriptions(all_group) == ["done", "hidden"]

    def test_done_and_delete_set_end(self):
        from app.services import task_runner

        done = self._add([], "done")
        gone = self._add([], "gone")
        task_runner.done_task(S["alice"], done["uuid"])
        task_runner.delete_task(S["alice"], gone["uuid"])
        for uuid in (done["uuid"], gone["uuid"]):
            assert task_runner.export_tasks(S["alice"], [uuid])[0]["end"]

    @pytest.mark.parametrize(
        "value,stored",
        [
            ("2030-01-01", "20300101T000000Z"),
            ("2030-01-01T10:30", "20300101T103000Z"),
            ("20300101T120000Z", "20300101T120000Z"),
        ],
    )
    def test_the_date_forms_the_fake_accepts(self, value, stored):
        """Under TZ=UTC, which this tier pins by fixture and which the fake assumes.

        The shipped image runs `TZ=Europe/Berlin`, where the binary stores the same bare
        date two or three hours earlier — see `TestTheBerlinZone`.
        """
        for field in ("due", "scheduled", "wait", "until"):
            task = self._add([f"{field}:{value}"], field)
            assert task[field] == stored, field

    def test_calc_prints_the_date_forms_and_echoes_any_other_word(self):
        from app.services import task_runner

        def calc(word):
            return task_runner.evaluate(S["alice"], word)

        assert calc("2030-01-01") == "2030-01-01T00:00:00"
        assert calc("2030-01-01T10:30") == "2030-01-01T10:30:00"
        assert calc("garbage") == "garbage"

    def test_a_passed_until_is_deleted_by_the_next_export(self):
        task = self._add(["until:2020-01-01"])
        assert task["status"] == "deleted"
        assert task["end"]

    def test_a_bad_priority_is_a_rejection(self):
        from app.services import task_runner

        with pytest.raises(task_runner.TaskwarriorRejected, match="priority"):
            task_runner.add_task(S["alice"], ["priority:X"], ["t"])

    def test_a_tag_with_a_leading_digit_becomes_text(self):
        """Why the fake refuses `+1abc` rather than storing it as a tag."""
        task = self._add(["+1abc"], "t")
        assert task.get("tags", []) == []

    def test_empty_free_text_leaves_the_description_alone(self):
        """Why the fake drops an empty word: a description cannot be cleared, only replaced.

        `modify -- ""` is rc 0 — no rejection to map to a 400 — and changes nothing, with or
        without a modifier beside it. `PUT /tasks/{uuid}` with `description: ""` is therefore
        a 200 carrying the old description, which is what the route description says.
        """
        from app.services import task_runner

        task = self._add([], "hello world")
        task_runner.modify_task(S["alice"], task["uuid"], [], [""])
        assert (
            task_runner.export_tasks(S["alice"], [task["uuid"]])[0]["description"] == "hello world"
        )

        task_runner.modify_task(S["alice"], task["uuid"], ["priority:H"], [""])
        after = task_runner.export_tasks(S["alice"], [task["uuid"]])[0]
        assert after["description"] == "hello world"
        assert after["priority"] == "H"

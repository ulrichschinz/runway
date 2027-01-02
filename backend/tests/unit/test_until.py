"""`until` never makes a task vanish on the spot (brief 0083).

Taskwarrior deletes a pending task by itself once its `until` has passed, on the next read. It reads
a bare day as that day's **first** moment, so "expires today" had passed before it was typed: the
task was gone in the reply to the request that set it, and the web UI said "Dieses Todo gibt es
nicht mehr". A bare day now counts to its end, which is what the field's description always said
("expires ... after this date"), and a moment already past is refused.

The fake's clock stands at 2026-09-19 10:00 UTC. The binary's half — its own expiry, its date words,
Berlin in winter and summer — is ``tests/container/test_real_task.py::TestUntil``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app.models import TaskCreate, TaskModify
from app.services import task_service

ALICE = "alice"
TODAY = "2026-09-19"
END_OF_TODAY = "20260919T235959Z"
PAST = ["2026-09-18", "2020-01-01", "2026-09-19T09:59", "20260919T100000Z", "0001-01-01T00:00"]


@pytest.fixture
def headers(registered) -> dict[str, str]:
    return {"Authorization": f"Bearer {registered['token']}"}


class TestTheReportedSequence:
    """Set a due day, then an expiry day: the todo must still be there. Over HTTP, as the web does."""

    @pytest.mark.parametrize("until", [TODAY, "2026-09-20", "2026-09-25", "2026-09-30"])
    @pytest.mark.parametrize("due", [TODAY, "2026-09-25"])
    @pytest.mark.parametrize("order", [("due", "until"), ("until", "due"), ("both",)])
    def test_the_task_survives(self, client, headers, due, until, order):
        uuid = client.post("/tasks", json={"description": "t"}, headers=headers).json()["uuid"]
        dates = {"due": due, "until": until}
        for field in order:
            body = dates if field == "both" else {field: dates[field]}
            r = client.put(f"/tasks/{uuid}", json=body, headers=headers)
            assert r.status_code == 200, r.text
            assert r.json()["status"] == "pending"
        listed = client.get("/tasks", headers=headers).json()
        assert [t["uuid"] for t in listed] == [uuid]
        assert listed[0]["until"] == until.replace("-", "") + "T235959Z"
        assert listed[0]["due"] == due.replace("-", "") + "T000000Z"

    def test_a_task_created_with_both_survives(self, client, headers):
        body = {"description": "t", "due": TODAY, "until": TODAY}
        r = client.post("/tasks", json=body, headers=headers)
        assert r.status_code == 201, r.text
        assert r.json()["status"] == "pending"
        assert r.json()["until"] == END_OF_TODAY


class TestAMomentAlreadyPast:
    @pytest.mark.parametrize("value", PAST)
    def test_modify_is_400_and_the_task_stays(self, client, headers, value):
        task = client.post("/tasks", json={"description": "t"}, headers=headers).json()
        body = {"until": value, "priority": "H"}
        r = client.put(f"/tasks/{task['uuid']}", json=body, headers=headers)
        assert r.status_code == 400, r.text
        assert "already past" in r.json()["detail"]
        after = client.get(f"/tasks/{task['uuid']}", headers=headers).json()
        assert (after["status"], after["until"], after["priority"]) == ("pending", None, None)

    @pytest.mark.parametrize("value", PAST)
    def test_create_is_400_and_writes_nothing(self, client, headers, fake_task, value):
        r = client.post("/tasks", json={"description": "t", "until": value}, headers=headers)
        assert r.status_code == 400, r.text
        assert client.get("/tasks", headers=headers).json() == []


class TestWhatIsStored:
    @pytest.mark.parametrize(
        "value,stored",
        [
            (TODAY, END_OF_TODAY),
            ("2026-09-19T10:01", "20260919T100100Z"),
            ("2026-09-19T18:00:00", "20260919T180000Z"),
            # An instant is taken as written, midnight too: only a day without a time is extended.
            ("2026-09-20T00:00", "20260920T000000Z"),
            ("2026-09-20T00:00+02:00", "20260919T220000Z"),
            ("20260920T220000Z", "20260920T220000Z"),
            ("2026-09-20T10:00:00.5Z", "20260920T100000Z"),
        ],
    )
    def test_the_checked_moment_is_the_one_written(self, fake_task, value, stored):
        task = task_service.create_task(ALICE, TaskCreate(description="t", until=value))
        assert (task.status, task.until) == ("pending", stored)

    @pytest.mark.parametrize("day,stored", [("2026-12-31", "22"), ("2027-07-01", "21")])
    def test_the_end_of_the_day_is_the_servers_in_winter_and_summer(
        self, fake_task, monkeypatch, day, stored
    ):
        now = datetime(2026, 9, 19, 10, 0, tzinfo=UTC).astimezone(ZoneInfo("Europe/Berlin"))
        monkeypatch.setattr(task_service, "_now", lambda: now)
        task = task_service.create_task(ALICE, TaskCreate(description="t", until=day))
        assert task.until == f"{day.replace('-', '')}T{stored}5959Z"
        assert task_service._local_day(task.until).isoformat() == day

    @pytest.mark.parametrize("value", ["garbage", "2026-02-30", "2030", "9999-12-31T23:59-05:00"])
    def test_a_value_nobody_can_resolve_is_refused(self, fake_task, value):
        """Not passed on: what we could not check is exactly what could delete the task."""
        with pytest.raises(ValueError, match="not a valid date for until"):
            task_service.create_task(ALICE, TaskCreate(description="t", until=value))
        assert not [c for c in fake_task.calls if c[1][0] == "add"]

    def test_clearing_still_clears(self, fake_task):
        task = task_service.create_task(ALICE, TaskCreate(description="t", until="2030-01-01"))
        cleared = task_service.modify_task(ALICE, task.uuid, TaskModify(until=""))
        assert (cleared.status, cleared.until) == ("pending", None)

    @pytest.mark.parametrize("field", ["due", "scheduled", "wait"])
    def test_the_other_dates_keep_the_first_moment_of_the_day(self, fake_task, field):
        task = task_service.create_task(ALICE, TaskCreate(description="t", **{field: TODAY}))
        assert getattr(task, field) == "20260919T000000Z"

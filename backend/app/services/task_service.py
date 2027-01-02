import os
import re
from datetime import UTC, date, datetime, time, tzinfo
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.models import (
    DEPENDS_MAX_ITEMS,
    DESCRIPTION_MAX,
    TAG_MAX,
    TAGS_MAX_ITEMS,
    GtdSummary,
    LastReview,
    LimitExceeded,
    ProjectOverview,
    Task,
    TaskCreate,
    TaskModify,
    validate_project_name,
)
from app.services import task_runner
from app.task_storage import TaskStore

# Re-exported for `app.main`'s 413 handler: be/app may reach be/services, and this keeps the
# adapter's name out of the assembly (brief 0073, RISK-SEC-004).
ArgumentTooLong = task_runner.ArgumentTooLong

UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)

VALID_PRIORITIES = {"H", "M", "L"}
# A tag we write or filter on (D3). Letters include umlauts (Python's Unicode `\w`); the first
# character is a letter, `_` or `@`, because Taskwarrior reads a leading `+`/`-` as a modifier
# and a leading digit or `.` as description text (`+1abc` becomes text, verified on 3.5.0).
# A comma is refused: `+@home,@office` is stored as ONE tag, never two.
TAG_RE = re.compile(r"^(?:@|[^\W\d])[\w@.-]*$")

# A tag Taskwarrior already holds, checked only when it is removed. Looser than TAG_RE after the
# first character, so legacy tags such as `@home,@office` or `a/b` stay removable, while nothing
# that could reshape the `-tag` modifier (whitespace, a sign, `:`, parentheses, quotes) gets
# through. The first character is a letter, `_`, `@`, `$` or `#`: Taskwarrior 3.5.0 reads `-1abc`,
# `-.x`, `-/a/`, `-[a]` and the like as description text, so `modify -1abc` would overwrite the
# description and keep the tag (verified). Such a tag cannot be removed through runway (400).
EXISTING_TAG_RE = re.compile(r"^(?:[^\W\d]|[@$#])[^\s():\"']*$")

# Which tasks a list sees, against Taskwarrior 3.5 (ADR 0036). A task whose `wait` lies in the
# future is hidden: `status:pending` no longer matches it, `status:waiting` does, and its export
# still says "pending". So PENDING means visible, HIDDEN means parked until a future date, and
# OPEN is both. Module constants, never interpolated: nothing a caller sends reaches them.
PENDING = ["status:pending"]
HIDDEN = ["status:waiting"]
OPEN = ["(", "status:pending", "or", "status:waiting", ")"]
COMPLETED = ["status:completed"]
# Everything a user still owns: the three statuses above, which is deliberately not "no
# filter at all". An unfiltered export also returns deleted tasks and the recurring parent
# template (status `recurring`, one row that is not a task anybody does) — verified on 3.5.0.
ALL = ["(", "status:pending", "or", "status:waiting", "or", "status:completed", ")"]

# What `status=` on the task list means (D12). `waiting` is Taskwarrior's waiting — a future
# `wait` date — not the `+waiting` GTD tag; `/gtd/waiting` is the tag.
TaskStatus = Literal["pending", "waiting", "completed", "all"]
_STATUS_FILTERS: dict[str, list[str]] = {
    "pending": PENDING,
    "waiting": HIDDEN,
    "completed": COMPLETED,
    "all": ALL,
}

# The GTD lists. The inbox is "no tag and no project": `project:` (empty) is "has no project";
# `-project` would mean "not tagged `project`" on 3.5 and let every untagged project task in.
GtdView = Literal["inbox", "next", "waiting", "someday", "tickler"]
_VIEW_FILTERS: dict[str, list[str]] = {
    "inbox": [*PENDING, "-TAGGED", "project:"],
    "next": [*PENDING, "+next"],
    "waiting": [*OPEN, "+waiting"],
    "someday": [*PENDING, "+someday"],
    "tickler": HIDDEN,
}

# At most this many tags in one list filter, and at most this many characters each. The
# tag regex bounds the alphabet but not the length, and a filter value is one of the few
# positions `--` cannot protect (RISK-SEC-004).
MAX_FILTER_TAGS = 10
MAX_FILTER_TAG_LENGTH = 100

# The stored form of every Taskwarrior date: UTC, basic ISO 8601.
_TW_STAMP = "%Y%m%dT%H%M%SZ"
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# How many tasks one list call may return at most, and the default of no limit.
MAX_LIMIT = 500


def _zone() -> tzinfo:
    """The server's zone as *rules*, not as today's offset (D10).

    `datetime.now().astimezone().tzinfo` is a fixed-offset snapshot of the moment it was
    taken — `CEST` (+02:00) in July, `CET` (+01:00) in December. Converting a stamp from
    the *other* half of the year with it lands a calendar day out, which is exactly the
    off-by-one the Berlin clock exists to remove: a bare `due:2026-07-15` is stored as
    `20260714T220000Z`, and read back with a +01:00 snapshot that is the 14th. `ZoneInfo`
    carries the transitions, so the conversion asks the rule that held at the stamp's own
    instant. `TZ` is what libc and the `task` binary read, so naming it here keeps the
    application, the binary and the compose declaration on one zone.
    """
    name = os.environ.get("TZ", "").lstrip(":")
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            pass  # an unset-by-rule or unknown TZ: fall back to what libc resolved
    return datetime.now().astimezone().tzinfo or UTC


def _now() -> datetime:
    """The one clock (D10): the server's local time, aware. Tests replace it with the fake's."""
    return datetime.now(_zone())


def _parse_tw(stamp: str) -> datetime:
    """A stored Taskwarrior timestamp as an aware datetime."""
    return datetime.strptime(stamp, _TW_STAMP).replace(tzinfo=UTC)


def _local_day(stamp: str) -> date:
    """The calendar day a stored timestamp falls on, in the server's zone (D10).

    Taskwarrior stores UTC and interprets a bare `YYYY-MM-DD` locally, so "due today" is a
    local-day question. The zone comes from `_now()`, the one clock, which tests replace —
    and which carries the zone's rules rather than one offset, so a stamp from the other
    side of a DST transition still lands on the day the binary wrote it (see `_zone`).
    """
    return _parse_tw(stamp).astimezone(_now().tzinfo).date()


def _validate_day(value: str) -> date:
    """A `YYYY-MM-DD` filter value. Taskwarrior's own date grammar is far wider (`eom`,
    `now+3d`); none of it reaches the binary, because these filters run in Python."""
    if not _DAY_RE.fullmatch(value):
        raise ValueError(f"Invalid date: {value!r}; use YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as e:
        raise ValueError(f"Invalid date: {value!r}; use YYYY-MM-DD") from e


def _validate_uuid(uuid: str) -> str:
    if not UUID_RE.match(uuid):
        raise ValueError(f"Invalid UUID: {uuid}")
    return uuid


def _validate_tag(tag: str) -> str:
    # fullmatch, not match: `$` also matches before a trailing newline.
    if not TAG_RE.fullmatch(tag):
        raise ValueError(f"Invalid tag: {tag}")
    return tag


def _validate_existing_tag(tag: str) -> str:
    if not EXISTING_TAG_RE.fullmatch(tag):
        raise ValueError(f"Invalid tag: cannot remove tag {tag!r}")
    return tag


def _tag_diff(current: list[str], desired: set[str]) -> tuple[list[str], list[str]]:
    """The (removals, additions) that turn `current` into `desired`.

    Only the difference is validated: a tag the task already carries and keeps is never
    checked, so a task holding a legacy tag stays editable from the web UI, which resends
    the full set on every save (D3).
    """
    have = set(current)
    removes = [_validate_existing_tag(t) for t in sorted(have - desired)]
    adds = [_validate_tag(t) for t in sorted(desired - have)]
    return removes, adds


def _check_grown_set(field: str, current: list[str], desired: set[str], bound: int) -> None:
    """A set over `bound` is refused only when it is also larger than the stored one: a task the
    previous deploy gave more tags or dependencies stays editable and may shrink, never grow."""
    if len(desired) > bound and len(desired) > len(set(current)):
        raise LimitExceeded(field, f"List should have at most {bound} items, not {len(desired)}")


def _depends_diff(current: list[str], desired: list[str]) -> list[str]:
    """Modifiers that turn `current` dependencies into `desired`.

    `depends:X` only ever adds on Taskwarrior 3.5; `depends:-X` removes one (verified).
    """
    wanted = {_validate_uuid(d) for d in desired}
    have = set(current)
    return [f"depends:-{d}" for d in sorted(have - wanted)] + [
        f"depends:{d}" for d in sorted(wanted - have)
    ]


def _raw_to_task(raw: dict) -> Task:
    return Task(
        uuid=raw["uuid"],
        id=raw.get("id", 0),
        description=raw["description"],
        status=raw["status"],
        urgency=raw.get("urgency", 0.0),
        project=raw.get("project"),
        tags=raw.get("tags", []),
        priority=raw.get("priority"),
        due=raw.get("due"),
        scheduled=raw.get("scheduled"),
        wait=raw.get("wait"),
        until=raw.get("until"),
        recur=raw.get("recur"),
        depends=raw.get("depends", []),
        annotations=raw.get("annotations", []),
        start=raw.get("start"),
        entry=raw.get("entry"),
        modified=raw.get("modified"),
        end=raw.get("end"),
    )


def _tag_filters(tags: list[str] | None) -> list[str]:
    """`+tag` filter tokens, AND-ed; each tag validated like one we would write (D3)."""
    tags = list(tags or [])
    if len(tags) > MAX_FILTER_TAGS:
        raise ValueError(f"At most {MAX_FILTER_TAGS} tags per filter")
    for t in tags:
        if len(t) > MAX_FILTER_TAG_LENGTH:
            raise ValueError(f"Tag too long: at most {MAX_FILTER_TAG_LENGTH} characters")
    return [f"+{_validate_tag(t)}" for t in tags]


def scope_key(tags: list[str] | None) -> str:
    """The canonical name of a set of scope tags: sorted, deduplicated, joined with `+` (D16).

    A review is recorded against the scope it covered, and the summary has to find that row
    again from the `tag` parameter it was called with. Two clients naming the same area in a
    different order — `ar+@work` and `@work+ar` — mean the same review, so the key is derived
    here rather than stored as sent, and `''` means "the whole system".

    `+` is the separator precisely because `TAG_RE` cannot contain one: Taskwarrior reads a
    leading `+` as a modifier, so no tag we would ever write can be mistaken for two.
    """
    return "+".join(sorted({token[1:] for token in _tag_filters(tags)}))


def list_tasks(store: TaskStore, filter_args: list[str] | None = None) -> list[Task]:
    raw_list = task_runner.export_tasks(store, filter_args)
    tasks = [_raw_to_task(r) for r in raw_list]
    tasks.sort(key=lambda t: t.urgency, reverse=True)
    return tasks


def search_tasks(
    store: TaskStore,
    *,
    status: str | None = None,
    include_done: bool | None = None,
    project: str | None = None,
    tags: list[str] | None = None,
    due_before: str | None = None,
    due_after: str | None = None,
    scheduled_before: str | None = None,
    completed_since: str | None = None,
    q: str | None = None,
    limit: int | None = None,
) -> list[Task]:
    """The task list with filters (ADR 0038).

    Two kinds of filter, kept apart on purpose:

    * **Taskwarrior's** — status, project and tags. Each value is validated before it is
      built into a token, because a filter is one of the two positions `--` cannot protect.
      The project match is `project.is:`, which is exact; the older `project:` is a prefix
      match, so `alpha` also returned `alpha.sub` and `alphabet`.
    * **Ours** — the four date filters, the text search and `limit`, applied in Python over
      the exported tasks. Taskwarrior's date grammar is a language of its own (`eom`,
      `now+3d`, `due.before`), and none of it needs to reach the binary for "the day before
      D". `q` stays here for a second reason: a description filter would put the user's own
      words into a filter position, the one place `--` cannot protect, and Taskwarrior would
      read `(`, `or` or `rc.` in them as grammar.

    Every value is validated before anything is exported, so a refused call never runs
    `task` at all.
    """
    if include_done and status is not None:
        raise ValueError("Send either status or include_done, not both")
    if status is None:
        if include_done:
            status = "all"
        elif completed_since is not None:
            status = "completed"
        else:
            status = "pending"
    if status not in _STATUS_FILTERS:
        raise ValueError(f"Invalid status: {status}")
    if completed_since is not None and status in ("pending", "waiting"):
        raise ValueError("completed_since needs status=completed or status=all")
    if limit is not None and not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")

    days = {
        name: _validate_day(value)
        for name, value in (
            ("due_before", due_before),
            ("due_after", due_after),
            ("scheduled_before", scheduled_before),
            ("completed_since", completed_since),
        )
        if value is not None
    }

    filters = list(_STATUS_FILTERS[status])
    if project is not None:
        filters.append(f"project.is:{validate_project_name(project)}")
    filters += _tag_filters(tags)

    tasks = list_tasks(store, filters)
    if "due_before" in days:
        tasks = [t for t in tasks if t.due and _local_day(t.due) < days["due_before"]]
    if "due_after" in days:
        tasks = [t for t in tasks if t.due and _local_day(t.due) > days["due_after"]]
    if "scheduled_before" in days:
        tasks = [
            t for t in tasks if t.scheduled and _local_day(t.scheduled) < days["scheduled_before"]
        ]
    if "completed_since" in days:
        tasks = [t for t in tasks if t.end and _local_day(t.end) >= days["completed_since"]]
    if q:
        needle = q.casefold()
        tasks = [t for t in tasks if needle in t.description.casefold()]

    if status == "completed":
        # Urgency is meaningless once a task is done; what a caller wants is the newest.
        tasks.sort(key=lambda t: t.end or "", reverse=True)
    return tasks[:limit] if limit is not None else tasks


def get_task(store: TaskStore, uuid: str) -> Task:
    _validate_uuid(uuid)
    raw_list = task_runner.export_tasks(store, [uuid])
    if not raw_list:
        raise ValueError("Task not found")
    return _raw_to_task(raw_list[0])


# The four date modifiers (brief 0074, plan M9). Finding SEC-007 — an `rc.` override inside a date
# value, which reaches the argv before `--` — is refuted on Taskwarrior 3.5.0: each argv element is
# one value and an embedded override is dropped (`tests/container`, `TestDateValuesAreOneArgument`).
# Defence in depth on top, not a fix: a date is one word. That admits the documented `YYYY-MM-DD` and
# `YYYY-MM-DDTHH:MM`, the stored `20261031T230000Z`, ISO with seconds or an offset, and every one-word
# Taskwarrior expression (`tomorrow`, `eom`, `now+3d`, `2026-W05`, `P3D`). It refuses whitespace
# inside the value (3.5.0 lexes it: `now + 1d` evaluates, `2026-01-01 10:00` silently drops the
# time, a newline turns the token into description text), `=`, `/`, quotes, shell characters,
# parentheses, control characters and anything not ASCII.
#
# A character set alone is not enough (second review of brief 0074): 3.5.0 evaluates a DOM
# reference inside a date — `rc.data.location`, `rc.<key>`, `system.os`, `tw.version`, `1.due` —
# and echoes the result in its refusal, the store's absolute path among them; and `rc.<key>:<v>`
# is the override's colon spelling, one word. So `DATE_DOM_RE` refuses a dot next to a letter
# (every DOM reference has one; no date form does — ISO fractional seconds are `.<digit>`) and
# `rc:` at a word start (the rc-file form). Both case-insensitive, as Taskwarrior is.
DATE_FIELDS = ("due", "scheduled", "wait", "until")
DATE_VALUE_RE = re.compile(r"[A-Za-z0-9:+.\-]+")
DATE_DOM_RE = re.compile(r"[A-Za-z]\.|\.[A-Za-z]|(?<![A-Za-z])rc:", re.IGNORECASE)


def _invalid_date(name: str, value: str) -> ValueError:
    return ValueError(
        f"{value!r} is not a valid date for {name}: use YYYY-MM-DD or YYYY-MM-DDTHH:MM; a "
        "Taskwarrior date expression is one word without spaces (now+3d, eom)"
    )


def _validate_date_value(name: str, value: str) -> str:
    """`value` stripped, if it is one date-shaped word; `""` if it was only whitespace.

    Taskwarrior 3.5.0 ignored surrounding whitespace, and read a whitespace-only value as `field:`
    (clear on modify, nothing on create), so stripping keeps both meanings. Only ASCII whitespace is
    stripped: a no-break space or any other non-ASCII character is refused like the rest.
    """
    stripped = value.strip(" \t\n\r\f\v")
    if stripped and (not DATE_VALUE_RE.fullmatch(stripped) or DATE_DOM_RE.search(stripped)):
        raise _invalid_date(name, value)
    return stripped


# A value that names its own time of day; the rest are days and Taskwarrior's words.
_INSTANT_RE = re.compile(r"^(?:\d{4}-\d{2}-\d{2}|\d{8})T\d")


def _evaluate_word(store: TaskStore, word: str) -> datetime:
    """A day or a Taskwarrior date word as a local moment; ValueError if it is neither."""
    found = task_runner.evaluate(store, word)
    if found.startswith(("P", "-P")):  # a duration, which a date field counts from now
        found = task_runner.evaluate(store, f"now{'' if found[0] == '-' else '+'}{found}")
    return datetime.strptime(found, "%Y-%m-%dT%H:%M:%S")


def _expiry(store: TaskStore, value: str | None) -> str | None:
    """An `until` value as the stored moment, which is never one that deletes the task at once.

    Taskwarrior deletes a pending task once its `until` has passed, on the next read, and reads a
    bare day as that day's first moment: "expires today" was over before it was typed, and the
    read-back after the write already returned a deleted task (brief 0083). So a day, or a word
    meaning one (`today`, `friday`), counts to its last second, and a moment already past is
    refused. The resolved stamp is what is written: the moment checked is the moment stored, and
    a value that cannot be resolved here is refused rather than left for the binary to read.
    """
    if value is None:
        return None
    value = _validate_date_value("until", value)
    if value == "":
        return value
    try:
        if _INSTANT_RE.match(value):
            moment = datetime.fromisoformat(value)
        else:
            moment = _evaluate_word(store, value)
            if moment.time() == time.min:
                moment = datetime.combine(moment.date(), time(23, 59, 59))
        now = _now()  # after the evaluation: the binary's own "now" must count as past
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=now.tzinfo)
        past = moment <= now
        stamp = "" if past else moment.astimezone(UTC).strftime(_TW_STAMP)
    except (ValueError, OverflowError) as e:
        raise _invalid_date("until", value) from e
    if past:
        raise ValueError(
            f"{value!r} is already past: a task is deleted once its until date has passed; "
            "use today or a later day"
        )
    return stamp


VALID_RECUR_RE = re.compile(
    r"^[0-9]*\s*(daily|weekly|monthly|yearly|days?|weeks?|months?|years?|[0-9]+[dwmy])$",
    re.IGNORECASE,
)


def _build_args(
    description: str | None,
    project: str | None,
    tags: list[str] | None,
    priority: str | None,
    due: str | None,
    scheduled: str | None,
    wait: str | None,
    until: str | None,
    recur: str | None,
    depends: list[str] | None,
    mode: Literal["create", "modify"],
    validate_project: bool = True,
) -> tuple[list[str], list[str]]:
    """Split a change into (modifiers, free text).

    Taskwarrior parses everything before `--` and treats everything after it as text, so the
    two cannot be interleaved. Returning them separately makes the trust boundary explicit in
    the type: modifiers are built here from validated values, free text is whatever the user
    typed and never reaches a parsed position (finding SEC-3).

    Tags and dependencies are emitted here only on create. On modify they are a set to
    reach from the task's current one, which needs a read first; `modify_task` does that.

    `validate_project` is False when the caller has established that the project name is the
    one the task already carries (D4). Another live user's task may hold a name today's rules
    would refuse; re-validating a value the client merely resends would lock that task.
    """
    mods: list[str] = []
    text: list[str] = [description] if description is not None else []
    args = mods  # modifiers only, from here down
    # One clear semantic for every scalar field (D7): on modify `""` emits `field:`, which
    # Taskwarrior reads as "remove it"; on create there is nothing to clear, so `""` is "not
    # given". Clearing recur or due on a recurring task is refused by Taskwarrior (rc 2, 400).
    fields = {
        "project": project,
        "priority": priority,
        "due": due,
        "scheduled": scheduled,
        "wait": wait,
        "until": until,
        "recur": recur,
    }
    for name, value in fields.items():
        if value is not None and name in DATE_FIELDS:
            value = _validate_date_value(name, value)
        if value is None or (value == "" and mode == "create"):
            continue
        if value == "":
            args.append(f"{name}:")
            continue
        if name == "priority" and value not in VALID_PRIORITIES:
            raise ValueError(f"Invalid priority: {value}")
        if name == "project" and validate_project:
            validate_project_name(value)
        if name == "recur":
            if not VALID_RECUR_RE.match(value.strip()):
                raise ValueError(f"Invalid recur value: {value}")
            value = value.strip()
        args.append(f"{name}:{value}")
    if mode == "create":
        for tag in tags or []:
            args.append(f"+{_validate_tag(tag)}")
        for dep in depends or []:
            args.append(f"depends:{_validate_uuid(dep)}")
    return mods, text


def create_task(store: TaskStore, task: TaskCreate) -> Task:
    mods, text = _build_args(
        task.description,
        task.project,
        task.tags,
        task.priority,
        task.due,
        task.scheduled,
        task.wait,
        _expiry(store, task.until),
        task.recur,
        task.depends,
        mode="create",
    )
    task_runner.add_task(store, mods, text)

    # Read back by Taskwarrior's own +LATEST virtual tag rather than by re-querying the
    # description. The old form put the user's text into a *filter* position — the one place
    # the `--` separator cannot protect — so the same string was an injection surface twice,
    # and it silently returned the wrong task whenever two tasks shared a description.
    latest = task_runner.export_latest(store)
    if latest:
        return _raw_to_task(latest[0])
    return list_tasks(store)[0]


def modify_task(store: TaskStore, uuid: str, task: TaskModify) -> Task:
    """Change the fields that are set; leave the rest alone.

    `tags` is the complete desired set, `tags_add`/`tags_remove` are deltas, and `depends`
    is a complete set too. Each set is reached from the task's current one by emitting
    `-tag`/`+tag` and `depends:-uuid`/`depends:uuid` as modifiers, before `--`: after it they
    would become description text. Before this, modify only ever added, so a tag or a
    dependency could never be removed.
    """
    _validate_uuid(uuid)
    if task.tags is not None and (task.tags_add or task.tags_remove):
        raise ValueError("Send either tags (full set) or tags_add/tags_remove, not both")
    tags_add = [_validate_tag(t) for t in task.tags_add or []]
    tags_remove = [_validate_existing_tag(t) for t in task.tags_remove or []]
    description = task.description
    long_description = description is not None and len(description) > DESCRIPTION_MAX
    # Read by uuid, which matches regardless of status, so a task hidden by a future `wait`
    # is re-tagged like any other. Needed for every set-shaped field, for a non-empty
    # project, whose name is validated only when it differs from the current one (D4), and for
    # a description over the bound, which is kept only when it is the stored one (brief 0073).
    needs_current = (
        task.tags is not None
        or bool(tags_add)
        or bool(tags_remove)
        or task.depends is not None
        or bool(task.project)
        or long_description
    )
    current = get_task(store, uuid) if needs_current else None
    if long_description:
        if current is None or description != current.description:
            raise LimitExceeded(
                "description", f"String should have at most {DESCRIPTION_MAX} characters"
            )
        description = None  # the stored description, resent unchanged: nothing to write
    project_is_new = bool(task.project) and (current is None or task.project != current.project)
    mods, text = _build_args(
        description,
        task.project,
        None,
        task.priority,
        task.due,
        task.scheduled,
        task.wait,
        _expiry(store, task.until),
        task.recur,
        None,
        mode="modify",
        validate_project=project_is_new,
    )
    if current is not None:
        if task.tags is not None or tags_add or tags_remove:
            if task.tags is not None:
                desired = set(task.tags)
            else:
                desired = (set(current.tags) | set(tags_add)) - set(tags_remove)
            _check_grown_set("tags", current.tags, desired, TAGS_MAX_ITEMS)
            field = "tags" if task.tags is not None else "tags_add"
            for tag in desired - set(current.tags):
                if len(tag) > TAG_MAX:
                    raise LimitExceeded(field, f"A tag should have at most {TAG_MAX} characters")
            removes, adds = _tag_diff(current.tags, desired)
            mods += [f"-{t}" for t in removes] + [f"+{t}" for t in adds]
        if task.depends is not None:
            if not task.depends:
                mods.append("depends:")
            else:
                _check_grown_set("depends", current.depends, set(task.depends), DEPENDS_MAX_ITEMS)
                mods += _depends_diff(current.depends, task.depends)

    if not mods and not text:
        return get_task(store, uuid)
    task_runner.modify_task(store, uuid, mods, text)
    return get_task(store, uuid)


def complete_task(store: TaskStore, uuid: str) -> None:
    _validate_uuid(uuid)
    task_runner.done_task(store, uuid)


def remove_task(store: TaskStore, uuid: str) -> None:
    _validate_uuid(uuid)
    task_runner.delete_task(store, uuid)


def start_task(store: TaskStore, uuid: str) -> Task:
    _validate_uuid(uuid)
    task_runner.start_task(store, uuid)
    return get_task(store, uuid)


def stop_task(store: TaskStore, uuid: str) -> Task:
    _validate_uuid(uuid)
    task_runner.stop_task(store, uuid)
    return get_task(store, uuid)


def annotate_task(store: TaskStore, uuid: str, text: str) -> Task:
    _validate_uuid(uuid)
    task_runner.annotate_task(store, uuid, text)
    return get_task(store, uuid)


def gtd_list(store: TaskStore, view: GtdView, tags: list[str] | None = None) -> list[Task]:
    """One GTD list, sorted by urgency; the tickler by `wait`, soonest first.

    The tickler sorts on the stored `wait` string: Taskwarrior exports every date in the same
    UTC basic format (`20300101T000000Z`), so string order is date order.
    """
    filters = [*_VIEW_FILTERS[view], *_tag_filters(tags)]
    tasks = list_tasks(store, filters)
    if view == "tickler":
        tasks.sort(key=lambda t: t.wait or "")
    return tasks


def project_tasks(store: TaskStore, name: str, tags: list[str] | None = None) -> list[Task]:
    """A project's visible tasks, matched exactly (D2).

    `project:X` is Taskwarrior's hierarchical prefix match, so `alpha` also returned
    `alpha.sub` and `alphabet`. A subproject is a project of its own here.

    The name is validated (D4): here it *is* the filter token, and over MCP it is an
    unencoded path segment. So a legacy name `PROJECT_RE` refuses is a 400 on this route
    even though `project_names` still lists it — its tasks stay reachable through the
    unfiltered list, and a rename brings the project view back (ADR 0038, Consequences).
    The reserved list is not applied: `overview` and `plans` are refused only where a name
    is created.
    """
    return list_tasks(
        store,
        [*PENDING, f"project.is:{validate_project_name(name)}", *_tag_filters(tags)],
    )


def project_names(store: TaskStore) -> list[str]:
    """Distinct project names across a user's open tasks, in first-seen order.

    Open includes tasks hidden by a future `wait`, so parking a project's only task in the
    tickler no longer drops the project from the list.

    Exists so routers never reach the Taskwarrior adapter directly: every call to the
    subprocess goes through this layer, which is where validation lives. The GTD router
    previously imported task_runner.export_tasks itself, which is the boundary breach
    RULE-ARCH-001 now forbids.
    """
    seen: dict[str, None] = {}
    for raw in task_runner.export_tasks(store, OPEN):
        project = raw.get("project")
        if project:
            seen[project] = None
    return list(seen.keys())


def _is_hidden(raw: dict, now: datetime) -> bool:
    """Taskwarrior's virtual waiting, decided here: a `wait` date still in the future.

    The export says `"status": "pending"` for such a task (ADR 0036), so hidden-ness is not
    readable from the status and has to be derived from the date — which is why the summary
    exports once with `OPEN` and sorts the tasks out in Python rather than running one
    filtered export per counter.
    """
    wait: str | None = raw.get("wait")
    return wait is not None and wait != "" and _parse_tw(wait) > now


def _open_raw(store: TaskStore) -> list[dict]:
    """One export of everything the user still owns and has not finished.

    Every counter in `summarize` and every project in `project_rollup` is a view over this
    one list. A counter per list would mean a dozen `task` invocations for one summary, and
    they would not even agree with each other: each would see the store at its own instant.
    """
    return task_runner.export_tasks(store, OPEN)


def project_rollup(raw: list[dict], now: datetime) -> dict[str, dict[str, int]]:
    """Per project name, how many open tasks it has and of which kind. Pure.

    `pending` counts the visible ones, `next` the visible `+next`, `waiting` every `+waiting`
    including the hidden, and `hidden` those parked by a future `wait` — the same reading of
    each list that `gtd_list` gives, so a project's numbers and its lists cannot disagree.
    """
    out: dict[str, dict[str, int]] = {}
    for task in raw:
        name = task.get("project")
        if not name:
            continue
        counts = out.setdefault(name, {"pending": 0, "next": 0, "waiting": 0, "hidden": 0})
        tags = task.get("tags", [])
        if _is_hidden(task, now):
            counts["hidden"] += 1
        else:
            counts["pending"] += 1
            if "next" in tags:
                counts["next"] += 1
        if "waiting" in tags:
            counts["waiting"] += 1
    return out


_NO_TASKS = {"pending": 0, "next": 0, "waiting": 0, "hidden": 0}


def _is_stalled(status: str, counts: dict[str, int], exists: bool) -> bool:
    """Nothing is moving this project (D14, ADR 0039).

    An **active** project with no `next` action, nothing `waiting` and nothing parked in the
    tickler. The three zeros are one idea: a project waiting on someone else, or deliberately
    parked until a date, is not stalled — the user already decided what happens next and the
    review has nothing to offer. `on_hold` and `done` are never stalled, which is the whole
    reason a status is stored at all: without it, the most valuable finding a review makes
    would name every project the user has consciously set aside, every single day.

    `exists` says whether the name is one a task carries or an explicit row holds. A name
    known only from the status table is not a project yet — the status route creates none —
    so it is never a finding: a mistyped name in one `PUT` would otherwise become a stalled
    project forever, and nothing deletes a status row. The overview still lists it, with
    `stalled: false`, so the typo is visible where it can be looked at rather than in the one
    line a review reports.

    One predicate for the summary and the overview, so the one-line finding and the list
    behind it cannot disagree.
    """
    return (
        exists
        and status == "active"
        and counts["next"] == 0
        and counts["waiting"] == 0
        and counts["hidden"] == 0
    )


def project_overview(
    store: TaskStore,
    explicit: dict[str, bool] | None = None,
    statuses: dict[str, str] | None = None,
) -> list[ProjectOverview]:
    """Every project the user has, with its counts, its status and whether it is stalled.

    Three sources, because a project can exist in three ways and a review has to see all of
    them: tasks name it (the rollup), somebody created it or gave it a plan (`explicit`), or
    somebody set a status on it (`statuses`). Order is first-seen: the projects with tasks
    first, in the order the export returns them, then the table's own rows by creation — a
    project nobody has touched in months should not lead the list.

    `explicit` maps each explicitly known project to whether it has a plan; a project missing
    from it is inferred, which is a fact worth reporting rather than hiding, because an
    inferred project has no purpose written down anywhere.

    A name that only the status table knows is listed too — that is how a status set before
    the first task, or a mistyped one, is ever seen again — but it is never stalled: it is a
    stored decision about a project, not a project (`_is_stalled`).
    """
    explicit = explicit or {}
    statuses = statuses or {}
    now = _now()
    rollup = project_rollup(_open_raw(store), now)
    names: dict[str, None] = dict.fromkeys(rollup)
    for name in (*explicit, *statuses):
        names.setdefault(name, None)
    out: list[ProjectOverview] = []
    for name in names:
        counts = rollup.get(name, _NO_TASKS)
        status = statuses.get(name, "active")
        out.append(
            ProjectOverview(
                name=name,
                status=status,
                explicit=name in explicit,
                has_plan=explicit.get(name, False),
                pending=counts["pending"],
                next=counts["next"],
                waiting=counts["waiting"],
                hidden=counts["hidden"],
                stalled=_is_stalled(status, counts, name in rollup or name in explicit),
            )
        )
    return out


def summarize(
    store: TaskStore,
    tags: list[str] | None = None,
    explicit: set[str] | None = None,
    statuses: dict[str, str] | None = None,
    last_review: LastReview | None = None,
) -> GtdSummary:
    """The counters a review or a reminder starts from, from one export (D14, D17).

    Counting happens here rather than in Taskwarrior because a dozen `+tag` exports would be
    a dozen subprocesses and a dozen different instants, and because "due today" is a
    local-day question the binary's filter grammar answers in its own dialect (`_local_day`,
    D10). Nothing a caller sends is interpolated into a filter: `tags` is validated and then
    compared in Python, and the export runs the module constant `OPEN`.

    `tags` narrows every counter **except** `inbox` and `inbox_oldest_entry`: a scoped
    repository still needs to know that unprocessed things exist, and an inbox item carries
    no tags by definition, so a scoped inbox count would always be zero and would hide the
    one thing GTD asks about first.

    `explicit` names the projects that exist as a row; it is what makes an explicit project
    with no open task at all visible as stalled. `statuses` maps the projects a status was
    stored for — explicit or inferred — to it; a project missing from it counts as `active`.
    A name that appears in `statuses` alone is a decision about a project rather than a
    project, so it is never stalled (`_is_stalled`); the overview lists it, the summary does
    not name it. Under a scope, projects without a single matching open task are dropped
    before the stalled test rather than reported: the point of a scope is that another area's
    project names never reach the transcript. The scope chooses which projects are named;
    each of them is then judged by all of its open tasks, because "has a next action" is a
    fact about the project, not about the scope.
    """
    wanted = {token[1:] for token in _tag_filters(tags)}
    explicit = explicit or set()
    statuses = statuses or {}
    now = _now()
    today = now.date()
    raw = _open_raw(store)

    visible = [t for t in raw if not _is_hidden(t, now)]
    inbox = [t for t in visible if not t.get("project") and not t.get("tags")]
    entries = sorted(t["entry"] for t in inbox if t.get("entry"))

    scoped = [t for t in raw if wanted <= set(t.get("tags", []))]
    scoped_visible = [t for t in scoped if not _is_hidden(t, now)]

    def day_at_most(task: dict, field: str) -> bool:
        return bool(task.get(field)) and _local_day(task[field]) <= today

    # A scope decides which projects are *named*, never how one is judged. Whether a project
    # has a next action is a fact about the project, and capture in a scoped repository stays
    # untagged, so judging by the scoped tasks alone would call a project stalled whose next
    # action simply does not carry the scope tag — a finding the review reports as a name,
    # with no further call the user could check it against.
    rollup = project_rollup(raw, now)
    # An explicit project with no task of its own is stalled, so the names have to come from
    # the rows as well as from the tasks — except under a scope, where a project with no
    # matching task is another area's business and is not named at all. A name that carries
    # nothing but a stored status is not a project here either; `_is_stalled` drops it.
    known = set(rollup) | explicit
    names = set(project_rollup(scoped, now)) if wanted else known | set(statuses)
    stalled = sorted(
        name
        for name in names
        if _is_stalled(statuses.get(name, "active"), rollup.get(name, _NO_TASKS), name in known)
    )

    return GtdSummary(
        today=today.isoformat(),
        inbox=len(inbox),
        inbox_oldest_entry=entries[0] if entries else None,
        # A task due today is not also overdue: the boundary is strict on one side only.
        overdue=sum(1 for t in scoped if t.get("due") and _local_day(t["due"]) < today),
        due_today=sum(1 for t in scoped if t.get("due") and _local_day(t["due"]) == today),
        next=sum(1 for t in scoped_visible if "next" in t.get("tags", [])),
        waiting=sum(1 for t in scoped if "waiting" in t.get("tags", [])),
        waiting_followup_due=sum(
            1 for t in scoped if "waiting" in t.get("tags", []) and day_at_most(t, "scheduled")
        ),
        someday=sum(1 for t in scoped_visible if "someday" in t.get("tags", [])),
        hidden=sum(1 for t in scoped if _is_hidden(t, now)),
        tickler_returned_today=sum(
            1 for t in scoped_visible if t.get("wait") and _local_day(t["wait"]) == today
        ),
        scheduled_passed=sum(
            1
            for t in scoped_visible
            if "waiting" not in t.get("tags", []) and day_at_most(t, "scheduled")
        ),
        unclarified=sum(
            1
            for t in scoped_visible
            if not t.get("project")
            and t.get("tags")
            and not {"next", "waiting", "someday"} & set(t["tags"])
        ),
        stalled_projects=stalled,
        last_review=last_review or LastReview(),
    )

"""Removes the local demo dataset rows this service owns (ui-integration 12.2-12.6).

Operator command only (``python -m app.cli demo-purge``), refused unless
``APP_ENV`` is ``dev``. Rows are found from declared roots (account ids, record
ids, job ids, CV version ids, or an email pattern) and then every row that
references a found row through a foreign key; they are deleted children first
in the caller's transaction. ``SPEC.ignored`` names, with a reason, every table
that is deliberately left alone, and a test fails when a table is neither
reachable nor ignored, so a table added later cannot be missed silently.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Column, MetaData, Table, delete, or_, select, text, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

DEMO_APP_ENV = "dev"
_BATCH = 500


class DemoPurgeRefused(RuntimeError):
    """The service is not the local development environment."""


@dataclass(frozen=True)
class Root:
    """Rows of ``table`` whose ``columns`` (any of them) hold a value of ``key``.

    ``key`` is an id set name (``accounts``, ``records``, ``jobs``,
    ``cv_versions``) or ``like:<pattern>`` for a SQL LIKE match.
    """

    table: str
    columns: tuple[str, ...]
    key: str
    # After selection, add this column's values of the found rows to an id set.
    exports: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class PurgeSpec:
    roots: tuple[Root, ...]
    ignored: dict[str, str] = field(default_factory=dict)
    # Append-only tables guarded by a trigger: their user triggers are disabled
    # inside this command's transaction only and re-enabled before it commits.
    suspended_triggers: tuple[str, ...] = ()


def load_metadata() -> MetaData:
    import app.models  # noqa: F401  (registers every table)
    from app.db.base import Base

    return Base.metadata


_BY_RECORD_OR_JOB = ("match_result", "match_task", "cv_guidance", "job_shortlist", "override_log")
_BY_CV_VERSION = ("parse_job", "raw_extraction", "structured_extraction", "erased_cv_version")

# Derived AI artifacts of demo records, demo jobs and demo CV versions.
SPEC = PurgeSpec(
    roots=(
        Root(
            "candidate_snapshot",
            ("account_identifier",),
            "accounts",
            exports=(("record_id", "records"),),
        ),
        Root("candidate_snapshot", ("record_id",), "records"),
        Root("job_snapshot", ("job_id",), "jobs"),
        *(
            Root(table, (column,), key)
            for table in _BY_RECORD_OR_JOB
            for column, key in (("record_id", "records"), ("job_id", "jobs"))
        ),
        *(Root(table, ("cv_version_id",), "cv_versions") for table in _BY_CV_VERSION),
        # Course links a demo HL_Admin created, and their history (skill-gap-insights).
        Root("course_link", ("actor_account_identifier",), "accounts"),
        Root("course_link_event", ("actor_account_identifier",), "accounts"),
        # A demo Candidate's alert setting, alerts and alert items (job-alerts); items
        # are found directly too, since an item need not point at an alert.
        Root("job_alert_setting", ("account_identifier",), "accounts"),
        Root("job_alert_setting", ("record_id",), "records"),
        Root("job_alert", ("account_identifier",), "accounts"),
        Root("job_alert_item", ("account_identifier",), "accounts"),
        Root("job_alert_item", ("job_id",), "jobs"),
    ),
    ignored={
        "model_invocation": "operational latency and outcome log; ids only, no content",
        "assistant_usage": "Assistant question counts per account and day; no content, "
        "deleted after 7 days by the reconciler",
        "community_skill_stat": "skill counts with no person or job id; rebuilt from the "
        "remaining data by the next insights refresh",
        "insights_run": "refresh times and totals only; no person or job id",
        "job_alert_run": "Alert_Run dates and sent/skipped/failed counts only; no person or job id",
        "email_delivery": "hashed delivery log for deduplication; no address or content",
    },
)


def check_environment(app_env: str) -> None:
    if app_env != DEMO_APP_ENV:
        raise DemoPurgeRefused(
            f"demo-purge refused: APP_ENV is {app_env!r}; it must be {DEMO_APP_ENV!r}."
        )


def reachable_tables(metadata: MetaData, spec: PurgeSpec) -> set[str]:
    """Root tables plus every table that references one through a foreign key."""
    found = {root.table for root in spec.roots}
    changed = True
    while changed:
        changed = False
        for table in metadata.sorted_tables:
            if table.name in found:
                continue
            if any(fk.column.table.name in found for fk in table.foreign_keys):
                found.add(table.name)
                changed = True
    return found


def _coerce(column: Column[Any], values: Iterable[str]) -> list[Any]:
    try:
        python_type = column.type.python_type
    except NotImplementedError:  # pragma: no cover - exotic column types
        python_type = str
    out: list[Any] = []
    for value in values:
        if python_type is uuid.UUID:
            try:
                out.append(uuid.UUID(value))
            except ValueError:
                continue
        else:
            out.append(value if python_type is not str else str(value))
    return out


def _chunks(values: Sequence[Any]) -> Iterable[Sequence[Any]]:
    for start in range(0, len(values), _BATCH):
        yield values[start : start + _BATCH]


def _pk_clause(table: Table, keys: Sequence[tuple[Any, ...]]) -> Any:
    pk = list(table.primary_key.columns)
    if len(pk) == 1:
        return pk[0].in_([key[0] for key in keys])
    return tuple_(*pk).in_(keys)


async def _select_keys(db: AsyncSession, table: Table, where: Any) -> set[tuple[Any, ...]]:
    pk = list(table.primary_key.columns)
    rows = await db.execute(select(*pk).where(where))
    return {tuple(row) for row in rows}


async def purge(
    db: AsyncSession,
    metadata: MetaData,
    spec: PurgeSpec,
    ids: dict[str, set[str]],
) -> dict[str, int]:
    """Delete the demo rows in ``db``'s transaction; returns deleted counts per table."""
    ids = {key: set(values) for key, values in ids.items()}
    selected: dict[str, set[tuple[Any, ...]]] = {}

    for root in spec.roots:
        table = metadata.tables[root.table]
        if root.key.startswith("like:"):
            pattern = root.key.removeprefix("like:")
            where = or_(*(table.c[name].like(pattern) for name in root.columns))
            keys = await _select_keys(db, table, where)
        else:
            keys = set()
            for name in root.columns:
                values = _coerce(table.c[name], ids.get(root.key, set()))
                for chunk in _chunks(values):
                    keys |= await _select_keys(db, table, table.c[name].in_(chunk))
        selected.setdefault(root.table, set()).update(keys)
        for column_name, id_set in root.exports:
            if keys:
                rows = await db.execute(
                    select(table.c[column_name]).where(_pk_clause(table, sorted(keys, key=str)))
                )
                ids.setdefault(id_set, set()).update(str(row[0]) for row in rows)

    changed = True
    while changed:
        changed = False
        for table in metadata.sorted_tables:
            for fk in table.foreign_keys:
                parent = fk.column.table
                parent_keys = selected.get(parent.name)
                if not parent_keys:
                    continue
                parent_pk = list(parent.primary_key.columns)
                if len(parent_pk) != 1 or parent_pk[0].name != fk.column.name:
                    raise RuntimeError(f"unsupported foreign key {fk.target_fullname}")
                values = [key[0] for key in parent_keys]
                found: set[tuple[Any, ...]] = set()
                for chunk in _chunks(values):
                    found |= await _select_keys(db, table, fk.parent.in_(chunk))
                before = selected.setdefault(table.name, set())
                if not found <= before:
                    before |= found
                    changed = True

    # Break reference cycles (for example cv_document <-> cv_version) first.
    for name, keys in selected.items():
        table = metadata.tables[name]
        for fk in table.foreign_keys:
            if fk.parent.nullable and fk.column.table.name in selected and keys:
                for chunk in _chunks(sorted(keys, key=str)):
                    await db.execute(
                        update(table)
                        .where(_pk_clause(table, chunk), fk.parent.is_not(None))
                        .values({fk.parent.name: None})
                    )

    suspended = [name for name in spec.suspended_triggers if selected.get(name)]
    for name in suspended:
        await db.execute(text(f'ALTER TABLE "{name}" DISABLE TRIGGER USER'))

    counts: dict[str, int] = {}
    for table in reversed(metadata.sorted_tables):
        doomed = selected.get(table.name)
        if not doomed:
            continue
        for chunk in _chunks(sorted(doomed, key=str)):
            await db.execute(delete(table).where(_pk_clause(table, chunk)))
        counts[table.name] = len(doomed)

    for name in suspended:
        await db.execute(text(f'ALTER TABLE "{name}" ENABLE TRIGGER USER'))
    return counts

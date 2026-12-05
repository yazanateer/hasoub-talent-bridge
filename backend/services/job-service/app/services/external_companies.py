"""External_Companies, Sources and Source_Approval (external-job-feed Requirements 1, 2,
20.4, 21.1).

Every method re-checks ``Role.HL_ADMIN`` itself, independently of the router (20.4).
A new Source is not Enabled; editing its configuration or removing it switches it
off, and only a new Source_Approval with a basis note switches it on (1.2, 1.3,
2.1). Re-enabling a disabled Source needs no new approval unless its configuration
changed since the last one. Nothing is deleted: a removed Source keeps its row,
jobs and history and is left out of lists and reads (1.5, 1.9). Every create,
edit, approve, disable, enable and remove appends an ``ExternalSourceAudit`` row
with the account, the time and the names of changed fields (21.1).
"""

import uuid
from collections.abc import Collection, Sequence

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.registry import build_adapters
from app.core.clock import Clock, utcnow
from app.models.enums import Provider, SourceAuditAction
from app.models.external_company import ExternalCompany
from app.models.external_source import ExternalSource
from app.models.external_source_audit import ExternalSourceAudit
from app.models.source_approval import SourceApproval
from app.models.source_run import SourceRun
from app.schemas.external_jobs import (
    ExternalCompanyCreateIn,
    ExternalCompanyOut,
    ExternalCompanyPatchIn,
    ExternalSourceCreateIn,
    ExternalSourceDetailOut,
    ExternalSourceOut,
    ExternalSourcePatchIn,
    LastSourceRunOut,
    SourceApprovalIn,
    SourceApprovalOut,
    SourceAuditEntryOut,
)
from app.services.errors import (
    Forbidden,
    NotFound,
    SourceApprovalRequired,
    SourceConflict,
    ValidationFailed,
)
from app.services.external_source_rules import provider_error, source_identifier_error
from app.services.session import Role, Session


class ExternalCompanyService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        app_env: str,
        min_interval_hours: float,
        clock: Clock = utcnow,
        providers: Collection[Provider] | None = None,
    ) -> None:
        self._db = db
        self._app_env = app_env
        self._min_interval_hours = min_interval_hours
        self._clock = clock
        # The Provider_Allowlist that can be read here: the Providers with an Adapter (2.4).
        self._providers = frozenset(providers if providers is not None else build_adapters())

    # -- companies ------------------------------------------------------------

    async def create_company(
        self, *, session: Session, body: ExternalCompanyCreateIn
    ) -> ExternalCompanyOut:
        self._authorize(session)
        now = self._clock()
        company = ExternalCompany(
            id=uuid.uuid4(), display_name=body.display_name, created_at=now, updated_at=now
        )
        self._db.add(company)
        await self._db.commit()
        return ExternalCompanyOut(
            id=company.id,
            display_name=company.display_name,
            created_at=company.created_at,
            updated_at=company.updated_at,
            sources=[],
        )

    async def list_companies(self, *, session: Session) -> list[ExternalCompanyOut]:
        self._authorize(session)
        companies = (
            await self._db.scalars(
                select(ExternalCompany).order_by(ExternalCompany.display_name, ExternalCompany.id)
            )
        ).all()
        sources = (
            await self._db.scalars(
                select(ExternalSource)
                .where(ExternalSource.removed_at.is_(None))
                .order_by(ExternalSource.created_at, ExternalSource.id)
            )
        ).all()
        outs = await self._source_outs(sources)
        by_company: dict[uuid.UUID, list[ExternalSourceOut]] = {}
        for source in sources:
            by_company.setdefault(source.external_company_id, []).append(outs[source.id])
        return [
            ExternalCompanyOut(
                id=c.id,
                display_name=c.display_name,
                created_at=c.created_at,
                updated_at=c.updated_at,
                sources=by_company.get(c.id, []),
            )
            for c in companies
        ]

    async def read_company(self, *, session: Session, company_id: uuid.UUID) -> ExternalCompanyOut:
        self._authorize(session)
        company = await self._company(company_id)
        sources = (
            await self._db.scalars(
                select(ExternalSource)
                .where(
                    ExternalSource.external_company_id == company.id,
                    ExternalSource.removed_at.is_(None),
                )
                .order_by(ExternalSource.created_at, ExternalSource.id)
            )
        ).all()
        outs = await self._source_outs(sources)
        return ExternalCompanyOut(
            id=company.id,
            display_name=company.display_name,
            created_at=company.created_at,
            updated_at=company.updated_at,
            sources=[outs[s.id] for s in sources],
        )

    async def patch_company(
        self, *, session: Session, company_id: uuid.UUID, body: ExternalCompanyPatchIn
    ) -> ExternalCompanyOut:
        self._authorize(session)
        company = await self._company(company_id)
        if company.display_name != body.display_name:
            company.display_name = body.display_name
            company.updated_at = self._clock()
            await self._db.commit()
        return await self.read_company(session=session, company_id=company_id)

    # -- sources --------------------------------------------------------------

    async def create_source(
        self, *, session: Session, company_id: uuid.UUID, body: ExternalSourceCreateIn
    ) -> ExternalSourceDetailOut:
        self._authorize(session)
        company = await self._company(company_id)
        self._validate(body.provider, body.source_identifier)
        await self._refuse_duplicate(body.provider, body.source_identifier, exclude=None)
        now = self._clock()
        source = ExternalSource(
            id=uuid.uuid4(),
            external_company_id=company.id,
            provider=body.provider,
            source_identifier=body.source_identifier,
            enabled=False,  # 1.2: read only after an approval
            min_interval_hours=self._min_interval_hours,
            created_at=now,
            updated_at=now,
        )
        self._db.add(source)
        self._audit(source, session, SourceAuditAction.CREATE, ["provider", "source_identifier"])
        await self._commit_unique()
        return await self._detail(source)

    async def read_source(
        self, *, session: Session, company_id: uuid.UUID, source_id: uuid.UUID
    ) -> ExternalSourceDetailOut:
        self._authorize(session)
        return await self._detail(await self._source(company_id, source_id))

    async def patch_source(
        self,
        *,
        session: Session,
        company_id: uuid.UUID,
        source_id: uuid.UUID,
        body: ExternalSourcePatchIn,
    ) -> ExternalSourceDetailOut:
        self._authorize(session)
        source = await self._source(company_id, source_id, lock=True)
        provider = body.provider or source.provider
        identifier = (
            body.source_identifier
            if body.source_identifier is not None
            else source.source_identifier
        )
        changed = [
            name
            for name, before, after in (
                ("provider", source.provider, provider),
                ("source_identifier", source.source_identifier, identifier),
            )
            if before != after
        ]
        if not changed:
            await self._db.commit()
            return await self._detail(source)
        self._validate(provider, identifier)
        await self._refuse_duplicate(provider, identifier, exclude=source.id)
        source.provider = provider
        source.source_identifier = identifier
        source.enabled = False  # 1.3: a new approval is needed
        source.updated_at = self._clock()
        self._audit(source, session, SourceAuditAction.EDIT, changed)
        await self._commit_unique()
        return await self._detail(source)

    async def remove_source(
        self, *, session: Session, company_id: uuid.UUID, source_id: uuid.UUID
    ) -> None:
        self._authorize(session)
        source = await self._source(company_id, source_id, lock=True)
        now = self._clock()
        source.enabled = False
        source.removed_at = now
        source.updated_at = now
        self._audit(source, session, SourceAuditAction.REMOVE, ["enabled", "removed_at"])
        await self._db.commit()

    async def approve_source(
        self,
        *,
        session: Session,
        company_id: uuid.UUID,
        source_id: uuid.UUID,
        body: SourceApprovalIn,
    ) -> ExternalSourceDetailOut:
        self._authorize(session)
        source = await self._source(company_id, source_id, lock=True)
        error = provider_error(source.provider, self._app_env)
        if error is not None:
            await self._db.rollback()
            raise ValidationFailed(["provider"], error)
        now = self._clock()
        self._db.add(
            SourceApproval(
                id=uuid.uuid4(),
                external_source_id=source.id,
                approved_by=session.account_id,
                note=body.note,
                approved_at=now,
            )
        )
        source.enabled = True
        source.updated_at = now
        self._audit(source, session, SourceAuditAction.APPROVE, ["enabled"])
        await self._db.commit()
        return await self._detail(source)

    async def disable_source(
        self, *, session: Session, company_id: uuid.UUID, source_id: uuid.UUID
    ) -> ExternalSourceDetailOut:
        """Stop reading from the next run; jobs, history and Linked_Jobs stay (1.5)."""
        self._authorize(session)
        source = await self._source(company_id, source_id, lock=True)
        if source.enabled:
            source.enabled = False
            source.updated_at = self._clock()
            self._audit(source, session, SourceAuditAction.DISABLE, ["enabled"])
        await self._db.commit()
        return await self._detail(source)

    async def enable_source(
        self, *, session: Session, company_id: uuid.UUID, source_id: uuid.UUID
    ) -> ExternalSourceDetailOut:
        """Re-enable a disabled Source whose configuration is unchanged since its last
        approval; otherwise a new approval is required (1.3)."""
        self._authorize(session)
        source = await self._source(company_id, source_id, lock=True)
        if source.enabled:
            await self._db.commit()
            return await self._detail(source)
        if not await self._approval_current(source):
            await self._db.rollback()
            raise SourceApprovalRequired()
        error = provider_error(source.provider, self._app_env)
        if error is not None:
            await self._db.rollback()
            raise ValidationFailed(["provider"], error)
        source.enabled = True
        source.updated_at = self._clock()
        self._audit(source, session, SourceAuditAction.ENABLE, ["enabled"])
        await self._db.commit()
        return await self._detail(source)

    # -- helpers ----------------------------------------------------------------

    @staticmethod
    def _authorize(session: Session) -> None:
        if session.role is not Role.HL_ADMIN:
            raise Forbidden()

    def _validate(self, provider: Provider, identifier: str) -> None:
        if provider not in self._providers:
            raise ValidationFailed(["provider"], "No adapter can read this provider yet.")
        error = provider_error(provider, self._app_env)
        if error is not None:
            raise ValidationFailed(["provider"], error)
        error = source_identifier_error(provider, identifier)
        if error is not None:
            raise ValidationFailed(["source_identifier"], error)

    async def _refuse_duplicate(
        self, provider: Provider, identifier: str, *, exclude: uuid.UUID | None
    ) -> None:
        statement = select(ExternalSource.id).where(
            ExternalSource.provider == provider,
            ExternalSource.source_identifier == identifier,
        )
        if exclude is not None:
            statement = statement.where(ExternalSource.id != exclude)
        if await self._db.scalar(statement) is not None:
            await self._db.rollback()
            raise SourceConflict()

    async def _commit_unique(self) -> None:
        try:
            await self._db.commit()
        except IntegrityError as exc:  # a concurrent create of the same Source (1.8)
            await self._db.rollback()
            raise SourceConflict() from exc

    def _audit(
        self,
        source: ExternalSource,
        session: Session,
        action: SourceAuditAction,
        changed_fields: list[str],
    ) -> None:
        self._db.add(
            ExternalSourceAudit(
                external_source_id=source.id,
                actor_id=session.account_id,
                action=action,
                changed_fields=changed_fields,
                created_at=self._clock(),
            )
        )

    async def _company(self, company_id: uuid.UUID) -> ExternalCompany:
        company = await self._db.get(ExternalCompany, company_id)
        if company is None:
            raise NotFound()
        return company

    async def _source(
        self, company_id: uuid.UUID, source_id: uuid.UUID, *, lock: bool = False
    ) -> ExternalSource:
        statement = select(ExternalSource).where(
            ExternalSource.id == source_id,
            ExternalSource.external_company_id == company_id,
            ExternalSource.removed_at.is_(None),
        )
        if lock:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        source = await self._db.scalar(statement)
        if source is None:
            raise NotFound()
        return source

    async def _approval_current(self, source: ExternalSource) -> bool:
        """An approval exists and no configuration edit came after it (audit order)."""
        last_approve = await self._db.scalar(
            select(func.max(ExternalSourceAudit.id)).where(
                ExternalSourceAudit.external_source_id == source.id,
                ExternalSourceAudit.action == SourceAuditAction.APPROVE,
            )
        )
        if last_approve is None:
            return False
        edited_after = await self._db.scalar(
            select(ExternalSourceAudit.id).where(
                ExternalSourceAudit.external_source_id == source.id,
                ExternalSourceAudit.action == SourceAuditAction.EDIT,
                ExternalSourceAudit.id > last_approve,
            )
        )
        return edited_after is None

    async def _source_outs(
        self, sources: Sequence[ExternalSource]
    ) -> dict[uuid.UUID, ExternalSourceOut]:
        ids = [s.id for s in sources]
        if not ids:
            return {}
        approvals: dict[uuid.UUID, SourceApproval] = {}
        for approval in await self._db.scalars(
            select(SourceApproval)
            .where(SourceApproval.external_source_id.in_(ids))
            .order_by(SourceApproval.approved_at)
        ):
            approvals[approval.external_source_id] = approval  # the newest wins
        runs: dict[uuid.UUID, SourceRun] = {}
        for run in await self._db.scalars(
            select(SourceRun)
            .where(SourceRun.external_source_id.in_(ids))
            .order_by(SourceRun.started_at)
        ):
            runs[run.external_source_id] = run
        return {s.id: _source_out(s, approvals.get(s.id), runs.get(s.id)) for s in sources}

    async def _detail(self, source: ExternalSource) -> ExternalSourceDetailOut:
        out = (await self._source_outs([source]))[source.id]
        approvals = (
            await self._db.scalars(
                select(SourceApproval)
                .where(SourceApproval.external_source_id == source.id)
                .order_by(SourceApproval.approved_at.desc())
            )
        ).all()
        audit = (
            await self._db.scalars(
                select(ExternalSourceAudit)
                .where(ExternalSourceAudit.external_source_id == source.id)
                .order_by(ExternalSourceAudit.created_at.desc(), ExternalSourceAudit.id.desc())
            )
        ).all()
        return ExternalSourceDetailOut(
            **out.model_dump(),
            approvals=[_approval_out(a) for a in approvals],
            audit=[
                SourceAuditEntryOut(
                    id=a.id,
                    actor_id=a.actor_id,
                    action=a.action,
                    changed_fields=list(a.changed_fields),
                    created_at=a.created_at,
                )
                for a in audit
            ],
        )


def _approval_out(approval: SourceApproval) -> SourceApprovalOut:
    return SourceApprovalOut(
        id=approval.id,
        approved_by=approval.approved_by,
        note=approval.note,
        approved_at=approval.approved_at,
    )


def _source_out(
    source: ExternalSource, approval: SourceApproval | None, run: SourceRun | None
) -> ExternalSourceOut:
    return ExternalSourceOut(
        id=source.id,
        external_company_id=source.external_company_id,
        provider=source.provider,
        source_identifier=source.source_identifier,
        enabled=source.enabled,
        min_interval_hours=source.min_interval_hours,
        last_run_at=run.started_at if run else None,
        created_at=source.created_at,
        updated_at=source.updated_at,
        latest_approval=_approval_out(approval) if approval else None,
        last_source_run=(
            LastSourceRunOut(
                id=run.id,
                ingestion_run_id=run.ingestion_run_id,
                outcome=run.outcome,
                started_at=run.started_at,
                ended_at=run.ended_at,
                error_category=run.error_category,
                error_message=run.error_message,
            )
            if run
            else None
        ),
    )

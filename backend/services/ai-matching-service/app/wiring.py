"""Builds the matching services for one database session from the shared peers.

The peers (model, embeddings, the clients of candidate-service, the job source
and the notes source, the match queue) live as long as the application. Services
live as long as one request or one worker task and are bound to its session.
The routers and the worker build their services here, so both see the same
configuration (matching-and-scoring 8.1, 8.3).
"""

from dataclasses import dataclass

from shared.email.engine import DeliveryEngine
from shared.email.observability import LoggingDeliveryLogSink
from shared.email.senders import build_email_sender
from shared.email.templates import TemplateRenderer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clients.applications import AppliedJobsClient
from app.clients.assistant_sources import (
    ApplicationSources,
    CandidateSources,
    IdentitySources,
    JobSources,
)
from app.clients.candidate_profiles import CandidateProfileClient
from app.clients.jobs import JobClient
from app.clients.notes import NotesClient
from app.core.config import Settings
from app.services.assistant.context import ContextBuilder
from app.services.email_delivery import SqlDeliveryStore
from app.services.guidance import GuidanceService
from app.services.insights.candidate import SkillInsightService
from app.services.insights.community import CommunityStatsService
from app.services.insights.course_links import CourseLinkService
from app.services.invocations import LoggedEmbeddingClient, LoggedModelClient
from app.services.job_alert_email import JobAlertNotifier
from app.services.job_alert_run import Contacts, JobAlertRunService
from app.services.job_alert_settings import JobAlertSettingService
from app.services.matching import MatchService
from app.services.queue import JobQueue
from app.services.search import SearchService
from app.services.shortlist import ShortlistService, TimelineClient
from app.services.snapshot import SnapshotSync
from app.services.tasks import MatchTaskService
from app.worker.match_worker import WorkerServices

# Seconds allowed for one applied-jobs batch (100 accounts) from application-service.
APPLIED_JOBS_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class MatchingPeers:
    settings: Settings
    # The guarded clients: every call is checked and logged as a ModelInvocation.
    model: LoggedModelClient
    embeddings: LoggedEmbeddingClient
    notes: NotesClient
    jobs: JobClient
    profiles: CandidateProfileClient
    candidate: TimelineClient
    # The queue of match tasks; parse jobs have their own.
    queue: JobQueue


def task_service(db: AsyncSession, peers: MatchingPeers) -> MatchTaskService:
    return MatchTaskService(db, peers.queue)


def match_service(db: AsyncSession, peers: MatchingPeers) -> MatchService:
    return MatchService(
        db,
        model=peers.model,
        notes=peers.notes,
        bands=peers.settings.band_thresholds,
        tasks=task_service(db, peers),
    )


def guidance_service(db: AsyncSession, peers: MatchingPeers) -> GuidanceService:
    return GuidanceService(db, model=peers.model, bands=peers.settings.band_thresholds)


def search_service(db: AsyncSession, peers: MatchingPeers) -> SearchService:
    return SearchService(
        db,
        model=peers.model,
        embeddings=peers.embeddings,
        notes=peers.notes,
        min_similarity=peers.settings.search_min_similarity,
        page_size_max=peers.settings.search_page_size_max,
    )


def shortlist_service(db: AsyncSession, peers: MatchingPeers) -> ShortlistService:
    return ShortlistService(db, candidate=peers.candidate, tasks=task_service(db, peers))


def snapshot_sync(db: AsyncSession, peers: MatchingPeers) -> SnapshotSync:
    return SnapshotSync(
        db,
        profiles=peers.profiles,
        notes=peers.notes,
        jobs=peers.jobs,
        embeddings=peers.embeddings,
    )


def community_stats(db: AsyncSession, peers: MatchingPeers) -> CommunityStatsService:
    return CommunityStatsService(db, threshold=peers.settings.insights_small_group_threshold)


def course_links(db: AsyncSession) -> CourseLinkService:
    return CourseLinkService(db)


def job_alert_settings(db: AsyncSession, settings: Settings) -> JobAlertSettingService:
    return JobAlertSettingService(db, link_secret=settings.job_alert_link_secret)


def skill_insights(db: AsyncSession, peers: MatchingPeers) -> SkillInsightService:
    return SkillInsightService(db, peers.settings.band_thresholds, course_links(db))


def worker_services(db: AsyncSession, peers: MatchingPeers) -> WorkerServices:
    return WorkerServices(
        sync=snapshot_sync(db, peers),
        matches=match_service(db, peers),
        guidance=guidance_service(db, peers),
        shortlist=shortlist_service(db, peers),
        tasks=task_service(db, peers),
        community=community_stats(db, peers),
    )


@dataclass(frozen=True)
class AssistantSources:
    """The Assistant's reads of other services, made with the Asker's own token."""

    candidates: CandidateSources
    jobs: JobSources
    applications: ApplicationSources
    identity: IdentitySources

    async def aclose(self) -> None:
        for source in (self.candidates, self.jobs, self.applications, self.identity):
            await source.aclose()


def assistant_sources(settings: Settings) -> AssistantSources:
    timeout = settings.assistant_source_timeout_seconds
    return AssistantSources(
        candidates=CandidateSources(
            base_url=settings.candidate_service_base_url, timeout_seconds=timeout
        ),
        jobs=JobSources(base_url=settings.job_service_base_url, timeout_seconds=timeout),
        applications=ApplicationSources(
            base_url=settings.application_service_base_url, timeout_seconds=timeout
        ),
        identity=IdentitySources(
            base_url=settings.identity_service_base_url, timeout_seconds=timeout
        ),
    )


def assistant_context(
    db: AsyncSession, peers: MatchingPeers, sources: AssistantSources
) -> ContextBuilder:
    return ContextBuilder(
        candidates=sources.candidates,
        jobs=sources.jobs,
        applications=sources.applications,
        identity=sources.identity,
        matches=match_service(db, peers),
        guidance=guidance_service(db, peers),
    )


def job_alert_run(
    settings: Settings, sessions: async_sessionmaker[AsyncSession], contacts: Contacts
) -> JobAlertRunService:
    """The Alert_Run with its peers: applied jobs, contacts and the email (job-alerts 3.5).

    Built only while JOB_ALERTS_ENABLED is true, so a service with alerts off needs
    no link secret and no peer key.
    """
    engine = DeliveryEngine(
        sender=build_email_sender(settings),
        renderer=TemplateRenderer(),
        store=SqlDeliveryStore(sessions),
        log_sink=LoggingDeliveryLogSink(),
        max_attempts=settings.email_max_attempts,
        dedup_window_seconds=settings.email_dedup_window_seconds,
    )
    sender = JobAlertNotifier(
        engine,
        link_base_url=settings.email_link_base_url,
        link_secret=settings.job_alert_link_secret or "",
        link_ttl_days=settings.job_alert_link_ttl_days,
    )
    applied = AppliedJobsClient(
        base_url=settings.application_service_base_url,
        internal_api_key=settings.application_service_internal_api_key,
        timeout_seconds=APPLIED_JOBS_TIMEOUT_SECONDS,
    )
    return JobAlertRunService(
        sessions,
        applied=applied,
        contacts=contacts,
        sender=sender,
        max_jobs=settings.job_alert_max_jobs,
        concurrency=settings.job_alert_send_concurrency,
    )

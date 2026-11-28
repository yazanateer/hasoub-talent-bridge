"""Domain errors raised by the service layer.

The API layer maps each to one HTTP status and the shared error envelope;
services never import FastAPI.
"""

from datetime import datetime

from app.models.enums import DeletionStatus, LifecycleState, ParseStatus


class ServiceError(Exception):
    code = "error"
    message = "The request could not be completed."

    def __init__(self, message: str | None = None, *, field: str | None = None) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message
        self.field = field


class ValidationFailed(ServiceError):
    """422: a submitted field is invalid."""

    code = "validation_error"
    message = "A submitted field is invalid."

    def __init__(
        self,
        message: str | None = None,
        *,
        field: str | None = None,
        fields: list[str] | None = None,
    ) -> None:
        # ``fields`` names every offending field when there is more than one.
        super().__init__(message, field=field or (fields[0] if fields else None))
        self.fields = fields


class UnsupportedCvFileType(ValidationFailed):
    """422: the upload is not a PDF or DOCX document (CV 2.1, 2.3)."""

    code = "cv_file_type_not_accepted"
    message = "The CV must be a PDF or DOCX document."

    def __init__(self) -> None:
        super().__init__(field="file")


class CvFileTooLarge(ValidationFailed):
    """422: the upload exceeds the Maximum_File_Size (CV 2.4)."""

    code = "cv_file_too_large"

    def __init__(self, max_bytes: int) -> None:
        super().__init__(f"The CV must be at most {max_bytes} bytes.", field="file")
        self.max_bytes = max_bytes


class EmptyCvFile(ValidationFailed):
    """422: the upload is zero bytes (CV 2.5)."""

    code = "cv_file_empty"
    message = "The CV file is empty."

    def __init__(self) -> None:
        super().__init__(field="file")


class AuthenticationRequired(ServiceError):
    """401: no authenticated session."""

    code = "unauthenticated"
    message = "Authentication is required."


class Forbidden(ServiceError):
    """403: authenticated but not permitted."""

    code = "forbidden"
    message = "You are not allowed to perform this action."


class NotACandidate(Forbidden):
    """403: identity-service confirms the registering account is not a Candidate (10.7)."""

    code = "not_a_candidate"
    message = "Only candidate accounts can register a candidate profile."


class NotFound(ServiceError):
    code = "not_found"
    message = "Not found."


class Conflict(ServiceError):
    """409: the request conflicts with the record's current state."""

    code = "conflict"
    message = "The request conflicts with the current state."


class AlreadyRegistered(Conflict):
    code = "already_registered"
    message = "This account already has a candidate record."


class CoolingPeriodActive(Conflict):
    """409: a declined account re-registered before the cooling period elapsed (7.3)."""

    code = "cooling_period_active"

    def __init__(self, earliest: datetime) -> None:
        super().__init__(f"Re-registration is permitted from {earliest.isoformat()}.")
        self.earliest = earliest


class NotEditable(Conflict):
    """409: the profile cannot be edited in the current lifecycle state (2.5)."""

    code = "not_editable"

    def __init__(self, state: LifecycleState) -> None:
        super().__init__(f"The profile is not editable while the candidate is {state.value}.")
        self.state = state


class TransitionNotPermitted(Conflict):
    """409: the (from, to) pair is not a permitted lifecycle transition (3.3)."""

    code = "transition_not_permitted"

    def __init__(self, current: LifecycleState, target: LifecycleState) -> None:
        super().__init__(
            f"Cannot move from {current.value} to {target.value}; "
            f"the candidate is currently {current.value}."
        )
        self.current = current
        self.target = target


class ParseTransitionNotPermitted(Conflict):
    """409: the (from, to) pair is not a permitted Parse_Status transition (CV 6.3)."""

    code = "parse_transition_not_permitted"

    def __init__(self, current: ParseStatus, target: ParseStatus) -> None:
        super().__init__(
            f"Cannot move the CV from {current.value} to {target.value}; "
            f"it is currently {current.value}."
        )
        self.current = current
        self.target = target


class CvStatusConflict(Conflict):
    """409: the CV version's Parse_Status does not allow the action (CV 7.5)."""

    code = "cv_status_conflict"

    def __init__(self, current: ParseStatus, action: str) -> None:
        super().__init__(f"Cannot {action} while the CV is {current.value}.")
        self.current = current


class SchedulingConflict(Conflict):
    """409: a scheduling action conflicts with the request's or Meeting's current state.

    ``code`` is one of SCHEDULING_CONFLICT_CODES; ``current_status`` is the current
    request status, Meeting status or Lifecycle_State the conflict is about.
    """

    def __init__(self, code: str, message: str, *, current_status: str | None = None) -> None:
        if code not in SCHEDULING_CONFLICT_CODES:
            raise ValueError(f"unknown scheduling conflict code {code!r}")
        super().__init__(message)
        self.code = code
        self.current_status = current_status


SCHEDULING_CONFLICT_CODES = frozenset(
    {
        "scheduling_request_exists",
        "scheduling_request_status_conflict",
        "counter_proposal_exists",
        "slot_unavailable",
        "meeting_not_started",
        "meeting_not_cancellable",
        "meeting_not_reschedulable",
        "outcome_exists",
    }
)


class SlotNotInProposal(ValidationFailed):
    """422: the selected Slot is not part of the proposal or counter-proposal (3.2, 4.8)."""

    code = "slot_not_in_proposal"
    message = "The selected slot is not part of the proposal."

    def __init__(self) -> None:
        super().__init__(field="slot_id")


# The fixed actor recorded for a scheduling action the system performs on its own
# (one-on-one-scheduling 12.8). Reserved: no scheduling action is system-initiated
# yet, and Reminders append no timeline entry (12.6).
SYSTEM_ACTOR_ID = "system:scheduling"


class DependencyUnavailable(ServiceError):
    """503: identity-service did not answer, timed out or returned an error (10.6)."""

    code = "dependency_unavailable"
    message = "A required service is unavailable. Try again shortly."


class ThreadWriteFailed(ServiceError):
    """503: a thread or Message could not be persisted; nothing was changed (threads 1.10, 2.13)."""

    code = "temporary_failure"
    message = "The message could not be saved. Try again shortly."


class OperationNotSupported(ServiceError):
    """405: Messages, Thread anchors and subjects cannot be changed or removed (threads 11.6)."""

    code = "operation_not_supported"
    message = "This operation is not supported."


class AuditUnavailable(ServiceError):
    """503: the File_View_Audit_Log entry could not be written, so no data is returned (9.7)."""

    code = "audit_unavailable"
    message = "The request could not be recorded. Try again shortly."


class DeletionConflict(Conflict):
    """409: the Deletion_Request's current status does not allow the action."""

    def __init__(self, current: DeletionStatus, message: str) -> None:
        super().__init__(message)
        self.current = current


class DeletionAlreadyOpen(Conflict):
    """409: the record already has an open Deletion_Request (12.2)."""

    code = "deletion_already_open"
    message = "A deletion request is already open for this candidate."


class DeletionNotCancellable(DeletionConflict):
    """409: only a Requested deletion request can be cancelled (12.5)."""

    code = "deletion_not_cancellable"

    def __init__(self, current: DeletionStatus) -> None:
        super().__init__(
            current, f"The deletion request cannot be cancelled; it is {current.value}."
        )


class DeletionNotFulfillable(DeletionConflict):
    """409: only a Requested deletion request can be fulfilled (13.2)."""

    code = "deletion_not_fulfillable"

    def __init__(self, current: DeletionStatus) -> None:
        super().__init__(
            current, f"The deletion request cannot be fulfilled; it is {current.value}."
        )


class DeletionNotRetryable(DeletionConflict):
    """409: retry applies to Erasing, Completed_Pending_Downstream and Completed (design D2)."""

    code = "deletion_not_retryable"

    def __init__(self, current: DeletionStatus) -> None:
        super().__init__(current, f"The deletion request cannot be retried; it is {current.value}.")


class ErasureStorageFailed(ServiceError):
    """502: an Original_File could not be deleted; status stays Erasing (13.10)."""

    code = "erasure_storage_failed"
    message = "Stored CV files could not be deleted. Retry the erasure."


class ActivityUnavailable(DependencyUnavailable):
    """503: application activity cannot be read, so the inactive-candidate rule
    cannot answer (admin-dashboard-and-analytics 7.6)."""

    code = "activity_unavailable"
    message = "Application activity is unavailable, so inactive candidates cannot be listed."


class InvalidPeriod(ValidationFailed):
    """422: an analytics period ends before it starts or spans more than 36 months (6.6)."""

    code = "invalid_period"
    message = "The period must end on or after its start and span at most 36 months."

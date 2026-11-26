"""Band_Lift_Estimate: the Band a stored result would reach with one more skill shown.

Pure arithmetic over a Match_Result's stored ``components`` (skill-gap-insights 2.1,
2.3, 2.4). It answers: if the Confirmed_Profile showed this one Gap skill in practice
(in work, study, a project or volunteering), all else unchanged, which Band would
the result be in? It uses the scorer's own weights, band floors and requirement rule,
so the estimate follows exactly the rules of the shown score. No model call, no
database, no clock.

Why the change is known in advance: a Gap earns nothing in ``scorer.score``. Shown in
practice, a ``required`` skill earns one more full share of ``WEIGHT_REQUIRED`` and one
more share of ``WEIGHT_EVIDENCE``; a ``nice_to_have`` skill earns one more share of
``WEIGHT_NICE_TO_HAVE``. ``semantic`` is left as it is.

Known limit: ``components`` are stored rounded to two decimals, so a result within
0.02 points of a rounding edge can land one point away from a full re-score. The
Frontend labels the value an estimate.
"""

from collections.abc import Mapping

from app.core.config import BandThresholds
from app.models.job_snapshot import JobSnapshot
from app.models.matching_enums import Band
from app.services.scorer import (
    WEIGHT_EVIDENCE,
    WEIGHT_NICE_TO_HAVE,
    WEIGHT_REQUIRED,
    GapSeverity,
    band_for,
    requirement_pairs,
)

# Every component ``scorer.score`` stores; a row missing one cannot be estimated.
COMPONENTS = ("required", "nice_to_have", "semantic", "evidence")
# Low to high; a lift is a move to a later entry.
BAND_ORDER = (Band.STRETCH, Band.POSSIBLE_FIT, Band.RECOMMENDED)


def requirement_counts(job: JobSnapshot) -> tuple[int, int]:
    """(R, N): the Job's distinct required and nice-to-have skills, as the scorer counts them."""
    required, nice = requirement_pairs(job.required_skills or [], job.nice_to_have_skills or [])
    return len(required), len(nice)


def lifted_score(
    components: Mapping[str, float], severity: GapSeverity | str, counts: tuple[int, int]
) -> int | None:
    """The score with that one Gap shown in practice; None when it cannot be computed (2.4).

    ``severity`` is read from stored JSON, so any other value gives None, not a guess.
    """
    values: list[float] = []
    for name in COMPONENTS:
        value = components.get(name)
        if not isinstance(value, int | float) or isinstance(value, bool):
            return None
        values.append(float(value))
    required, nice = counts
    if severity == "required":
        if required <= 0:
            return None
        delta = (WEIGHT_REQUIRED + WEIGHT_EVIDENCE) / required
    elif severity == "nice_to_have":
        if nice <= 0:
            return None
        delta = WEIGHT_NICE_TO_HAVE / nice
    else:
        return None
    # The same rounding and clamping as ``scorer.score``.
    return max(0, min(100, int(sum(values) + delta + 0.5)))


def lifted_band(
    components: Mapping[str, float],
    severity: GapSeverity | str,
    counts: tuple[int, int],
    bands: BandThresholds,
) -> Band | None:
    """The Band with that one Gap shown in practice; None when it cannot be computed (2.4)."""
    lifted = lifted_score(components, severity, counts)
    return None if lifted is None else band_for(lifted, bands)


def band_rises(before: Band, after: Band | None) -> bool:
    """Whether ``after`` is a higher Band than ``before``; False when there is no estimate."""
    return after is not None and BAND_ORDER.index(after) > BAND_ORDER.index(before)

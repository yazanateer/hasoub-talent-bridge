"""The Assistant's projections against the other services' published schemas (2.5).

For every endpoint a source reads, an example response is generated from that
service's OpenAPI schema (copied in tests/contracts/assistant_*_v1.json) and read
into the projection. Every field a projection declares must also exist in the
published schema, so a field renamed or removed upstream fails here instead of
silently giving the Assistant nothing.
"""

import json
import types
import typing
from pathlib import Path
from typing import Any, get_args, get_origin

import pytest
from pydantic import BaseModel

from app.schemas import assistant_context as ctx

HERE = Path(__file__).resolve().parent

# (service file, path, projection, response kind): "object" reads the body as the
# projection; "list" reads each array item as the projection.
CASES: list[tuple[str, str, type[BaseModel], str]] = [
    ("candidate_service", "/candidates/me", ctx.CandidateSelf, "object"),
    ("candidate_service", "/candidates/me/cv", ctx.CvSelf, "object"),
    ("candidate_service", "/candidates/me/scheduling-request", ctx.SchedulingSelf, "object"),
    ("candidate_service", "/candidates/me/threads", ctx.ThreadPage, "object"),
    ("candidate_service", "/admin/candidates", ctx.CandidatePage, "object"),
    ("candidate_service", "/admin/review-queue", ctx.CandidateListItem, "list"),
    ("candidate_service", "/admin/meetings", ctx.MeetingAdmin, "list"),
    ("candidate_service", "/admin/meetings/pending-outcome", ctx.MeetingAdmin, "list"),
    (
        "candidate_service",
        "/admin/candidates/{record_id}/file",
        ctx.CandidateFileForAssistant,
        "object",
    ),
    ("job_service", "/candidate/jobs", ctx.OpenJobPage, "object"),
    ("job_service", "/referrer/jobs", ctx.ReferrerJobPage, "object"),
    ("job_service", "/referrer/threads", ctx.ReferrerThreadPage, "object"),
    ("job_service", "/admin/jobs", ctx.AdminJobPage, "object"),
    ("application_service", "/candidate/applications", ctx.OwnApplicationPage, "object"),
    ("application_service", "/admin/applications", ctx.AdminApplicationPage, "object"),
    ("identity_service", "/referrers/me/profile", ctx.ReferrerSelf, "object"),
    ("identity_service", "/admin/referrers/queue", ctx.ReferrerAwaiting, "list"),
]


def _snapshot(service: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(
        (HERE / f"assistant_{service}_v1.json").read_text(encoding="utf-8")
    )
    return loaded


def _resolve(schema: dict[str, Any], components: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        schema = components[schema["$ref"].rsplit("/", 1)[-1]]
    if "allOf" in schema and len(schema["allOf"]) == 1:
        return _resolve(schema["allOf"][0], components)
    return schema


def _non_null(schema: dict[str, Any], components: dict[str, Any]) -> dict[str, Any]:
    schema = _resolve(schema, components)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [o for o in schema[key] if _resolve(o, components).get("type") != "null"]
            return _resolve(options[0], components)
    return schema


# Some services publish instants as plain strings (a custom UTC type without a
# format); real responses carry ISO timestamps, so date-like names get one.
_INSTANT_NAMES = ("start", "end")


def _looks_like_instant(name: str) -> bool:
    return name in _INSTANT_NAMES or name.endswith(("_at", "_start"))


def example(schema: dict[str, Any], components: dict[str, Any], name: str = "") -> Any:
    """A value valid for the schema, with every property filled and nulls avoided."""
    schema = _non_null(schema, components)
    if schema.get("type") == "string" and not schema.get("format") and _looks_like_instant(name):
        return "2026-11-26T08:00:00Z"
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    fmt = schema.get("format")
    if kind == "object" or "properties" in schema:
        props = schema.get("properties", {})
        if props:
            return {key: example(sub, components, key) for key, sub in props.items()}
        extra = schema.get("additionalProperties")
        return {"key": example(extra, components)} if isinstance(extra, dict) else {}
    if kind == "array":
        return [example(schema.get("items", {}), components, name)]
    if kind == "string":
        return {
            "date-time": "2026-11-26T08:00:00Z",
            "date": "2026-11-26",
            "uuid": "11111111-1111-1111-1111-111111111111",
            "email": "someone@example.org",
            "uri": "https://example.org/x",
        }.get(fmt or "", "text")
    if kind == "integer":
        return 1
    if kind == "number":
        return 1.0
    if kind == "boolean":
        return True
    return "text"


def _model_of(annotation: Any) -> type[BaseModel] | None:
    origin = get_origin(annotation)
    if origin in (list, tuple):
        return _model_of(get_args(annotation)[0])
    if origin in (typing.Union, types.UnionType):
        for arg in get_args(annotation):
            if arg is not type(None):
                return _model_of(arg)
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation
    return None


def _object_schema(schema: dict[str, Any], components: dict[str, Any]) -> dict[str, Any]:
    schema = _non_null(schema, components)
    if schema.get("type") == "array":
        return _object_schema(schema.get("items", {}), components)
    return schema


def missing_fields(
    model: type[BaseModel], schema: dict[str, Any], components: dict[str, Any], where: str
) -> list[str]:
    obj = _object_schema(schema, components)
    props = obj.get("properties", {})
    missing: list[str] = []
    for name, info in model.model_fields.items():
        if name not in props:
            missing.append(f"{where}.{name}")
            continue
        nested = _model_of(info.annotation)
        if nested is not None:
            missing += missing_fields(nested, props[name], components, f"{where}.{name}")
    return missing


@pytest.mark.parametrize(
    ("service", "path", "projection", "kind"), CASES, ids=[c[1] for c in CASES]
)
def test_projection_reads_an_example_of_the_published_response(
    service: str, path: str, projection: type[BaseModel], kind: str
) -> None:
    snapshot = _snapshot(service)
    body = example(snapshot["responses"][path], snapshot["components"])

    if kind == "list":
        assert isinstance(body, list)
        for item in body:
            projection.model_validate(item)
    else:
        projection.model_validate(body)


@pytest.mark.parametrize(
    ("service", "path", "projection", "kind"), CASES, ids=[c[1] for c in CASES]
)
def test_every_projected_field_exists_upstream(
    service: str, path: str, projection: type[BaseModel], kind: str
) -> None:
    snapshot = _snapshot(service)
    schema = snapshot["responses"][path]

    assert missing_fields(projection, schema, snapshot["components"], projection.__name__) == []


def test_every_snapshot_endpoint_is_checked() -> None:
    checked = {(service, path) for service, path, _, _ in CASES}
    for file in HERE.glob("assistant_*_v1.json"):
        service = file.stem.removeprefix("assistant_").removesuffix("_v1")
        for path in json.loads(file.read_text(encoding="utf-8"))["responses"]:
            assert (service, path) in checked, f"{service} {path} has no projection test"

"""An in-memory stand-in for the five services' public contracts the demo uses."""

import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx

ADMIN_TOKEN_PREFIX = "tok-"


@dataclass
class World:
    accounts: dict[str, dict[str, Any]] = field(default_factory=dict)  # email -> account
    profiles: dict[str, dict[str, Any]] = field(default_factory=dict)  # account id -> profile
    records: dict[str, dict[str, Any]] = field(default_factory=dict)  # record id -> record
    requests: dict[str, dict[str, Any]] = field(default_factory=dict)  # record id -> request
    cv: dict[str, dict[str, Any]] = field(default_factory=dict)  # record id -> version
    jobs: dict[str, dict[str, Any]] = field(default_factory=dict)
    applications: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    threads: dict[str, dict[str, Any]] = field(default_factory=dict)
    course_links: list[dict[str, Any]] = field(default_factory=list)
    # False: no insights refresh has run, as before the match worker gets to it.
    insights_computed: bool = True
    creates: list[str] = field(default_factory=list)
    password: str = "demo-local-only-2026"

    def add_account(self, email: str, role: str) -> dict[str, Any]:
        account = {"id": str(uuid.uuid4()), "email": email, "role": role}
        self.accounts[email] = account
        return account

    def by_token(self, request: httpx.Request) -> dict[str, Any]:
        token = request.headers["Authorization"].removeprefix("Bearer ")
        email = token.removeprefix(ADMIN_TOKEN_PREFIX)
        return self.accounts[email]

    def own_record(self, account: dict[str, Any]) -> dict[str, Any] | None:
        return next(
            (r for r in self.records.values() if r["account_identifier"] == account["id"]), None
        )


def _json(status: int, body: Any = None) -> httpx.Response:
    return httpx.Response(status, json=body) if body is not None else httpx.Response(status)


def handler(world: World) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        port = request.url.port
        path = request.url.path
        method = request.method
        body: dict[str, Any] = {}
        if request.content and request.headers.get("content-type", "").startswith(
            "application/json"
        ):
            body = json.loads(request.content)
        if path == "/health/ready":
            return _json(200, {"status": "ok"})
        if method == "POST" and path not in ("/auth/login",):
            world.creates.append(f"{port} {path}")

        if port == 8001:  # identity
            if path == "/auth/login":
                account = world.accounts.get(body["email"])
                if account is None or body["password"] != world.password:
                    return _json(401, {"error": {"code": "invalid_credentials"}})
                return _json(200, {"access_token": ADMIN_TOKEN_PREFIX + body["email"]})
            if path == "/accounts" and method == "GET":
                email = request.url.params.get("email")
                return _json(200, [world.accounts[email]] if email in world.accounts else [])
            if path == "/accounts" and method == "POST":
                return _json(201, world.add_account(body["email"], body["role"]))
            if path == "/referrers/me/profile":
                me = world.by_token(request)
                if method == "GET":
                    found = world.profiles.get(me["id"])
                    return _json(200, found) if found else _json(404, {"error": {}})
                world.profiles[me["id"]] = {**body, "approval_state": "Pending_Approval"}
                return _json(201, world.profiles[me["id"]])
            match = re.fullmatch(r"/admin/referrers/(.+)/approve", path)
            if match:
                world.profiles[match[1]]["approval_state"] = "Approved"
                return _json(200, world.profiles[match[1]])

        if port == 8002:  # candidate
            if path == "/candidates/me":
                record = world.own_record(world.by_token(request))
                return _json(200, record) if record else _json(404, {"error": {}})
            if path == "/candidates" and method == "POST":
                me = world.by_token(request)
                rid = str(uuid.uuid4())
                world.records[rid] = {
                    "id": rid,
                    "account_identifier": me["id"],
                    "lifecycle_state": "Registered",
                    **body,
                }
                return _json(201, world.records[rid])
            match = re.fullmatch(r"/admin/candidates/([^/]+)", path)
            if match and method == "GET":
                return _json(200, world.records[match[1]])
            match = re.fullmatch(r"/admin/candidates/([^/]+)/(review|approve|decline)", path)
            if match:
                target = {
                    "review": "Under_Review",
                    "approve": "Approved_Active",
                    "decline": "Declined",
                }[match[2]]
                world.records[match[1]]["lifecycle_state"] = target
                return _json(200, world.records[match[1]])
            match = re.fullmatch(r"/admin/candidates/([^/]+)/scheduling-requests", path)
            if match:
                world.requests[match[1]] = {
                    "id": str(uuid.uuid4()),
                    "status": "Proposed",
                    "slots": [{"id": "s1"}, {"id": "s2"}],
                }
                return _json(201, world.requests[match[1]])
            if path == "/candidates/me/scheduling-request":
                record = world.own_record(world.by_token(request))
                found = world.requests.get(record["id"]) if record else None
                return _json(200, found) if found else _json(404, {"error": {}})
            match = re.fullmatch(r"/candidates/me/scheduling-requests/([^/]+)/select", path)
            if match:
                record = world.own_record(world.by_token(request))
                assert record is not None
                world.requests[record["id"]]["status"] = "Confirmed"
                record["lifecycle_state"] = "One_on_One_Scheduled"
                return _json(200, world.requests[record["id"]])
            if path == "/candidates/me/cv":
                record = world.own_record(world.by_token(request))
                assert record is not None
                if method == "POST":
                    world.cv[record["id"]] = {
                        "id": str(uuid.uuid4()),
                        "is_current": True,
                        "parse_status": "Parsed",
                    }
                    return _json(201, world.cv[record["id"]])
                found = world.cv.get(record["id"])
                return _json(200, {"versions": [found]}) if found else _json(404, {"error": {}})
            match = re.fullmatch(r"/candidates/me/cv/versions/([^/]+)/confirm", path)
            if match:
                record = world.own_record(world.by_token(request))
                assert record is not None
                world.cv[record["id"]]["parse_status"] = "Confirmed"
                return _json(200, world.cv[record["id"]])
            match = re.fullmatch(r"/admin/candidates/([^/]+)/threads", path)
            if match and method == "GET":
                items = [t for t in world.threads.values() if t["record"] == match[1]]
                return _json(200, {"items": items})
            if match:
                tid = str(uuid.uuid4())
                world.threads[tid] = {
                    "id": tid,
                    "record": match[1],
                    "subject": body["subject"],
                    "keys": [],
                }
                return _json(201, {"thread": world.threads[tid]})
            match = re.fullmatch(r"/candidates/me/threads/([^/]+)/messages", path)
            if match:
                thread = world.threads[match[1]]
                if body["post_key"] not in thread["keys"]:
                    thread["keys"].append(body["post_key"])
                    return _json(201, {"id": "m"})
                world.creates.pop()  # an idempotent repeat creates nothing
                return _json(200, {"id": "m"})

        if port == 8003:  # job
            if path == "/admin/jobs" and method == "GET":
                return _json(200, {"items": list(world.jobs.values()), "next_cursor": None})
            if path == "/referrer/jobs" and method == "GET":
                me = world.by_token(request)
                mine = [j for j in world.jobs.values() if j["posted_by"] == me["id"]]
                return _json(200, {"items": mine, "next_cursor": None})
            if path in ("/admin/jobs", "/referrer/jobs"):
                me = world.by_token(request)
                jid = str(uuid.uuid4())
                world.jobs[jid] = {"id": jid, "posted_by": me["id"], **body}
                return _json(201, world.jobs[jid])

        if port == 8004:  # application
            me = world.by_token(request)
            match = re.fullmatch(r"/candidate/applications/by-job/(.+)", path)
            if match:
                found = world.applications.get((me["id"], match[1]))
                return _json(200, found) if found else _json(404, {"error": {}})
            if path == "/candidate/applications":
                app = {"id": str(uuid.uuid4()), "status": "Interested", "job_id": body["job_id"]}
                world.applications[(me["id"], body["job_id"])] = app
                return _json(201, {"application": app, "created": True})
            match = re.fullmatch(r"/candidate/applications/([^/]+)/status", path)
            if match:
                for app in world.applications.values():
                    if app["id"] == match[1]:
                        app["status"] = body["status"]
                        return _json(200, app)

        if port == 8005:  # ai-matching
            if path == "/matches/me":
                return _json(200, [{"job": {"job_id": j}} for j in world.jobs])
            if path.endswith("/ranking"):
                return _json(404, {"error": {"code": "not_found"}})
            if path == "/admin/insights/course-links" and method == "GET":
                return _json(200, world.course_links)
            if path == "/admin/insights/course-links" and method == "POST":
                link = {"id": str(uuid.uuid4()), **body}
                world.course_links.append(link)
                return _json(201, link)
            if path == "/admin/insights/skills":
                skills = sorted(
                    {s.lower() for j in world.jobs.values() for s in j["required_skills"]}
                )
                return _json(
                    200,
                    {
                        "skills": [{"skill": s} for s in skills],
                        "open_jobs": len(world.jobs),
                        "eligible_candidates": 2,
                        "computed_at": "2026-11-28T12:00:00Z" if world.insights_computed else None,
                    },
                )
        return _json(500, {"error": {"code": "unhandled", "path": path}})

    return httpx.MockTransport(handle)

# Design Document

**Status:** approved (2026-10-25)

## Overview

This design implements the reusable transactional-email capability for Hasoub
Talent Bridge. It is **shared technical infrastructure, not a new
microservice**: the five-service architecture (identity, candidate, job,
application, ai-matching) is preserved. The reusable technical code — the
`Email_Sender_Interface` contract, Template rendering, the `Delivery_State`
model, idempotency and bounded-retry logic, the `LocalEmailSink`, and the
documented `SesEmailSender` slot — lives in `backend/shared/`, where
`structure.md` and `AGENTS.md` allow cross-cutting technical code and forbid
domain logic. Each Owning_Service keeps its existing notification seam and its
product workflow; the seam becomes a **thin adapter** that builds a prepared
message from already-owned data and calls the shared interface. The decision of
**when and why** to notify, what a message means, and the durability of the
originating transaction all stay in the Owning_Service.

The two Owning_Services and their existing seams are consumed unchanged in
signature:

- **`identity-service`** — `app/services/notifications.py` defines the
  `TokenNotifier` protocol (`send_verification(email, token)`,
  `send_password_reset(email, token)`), today backed by `LoggingTokenNotifier`
  with a dev-only token reveal, wired in `app/main.py` and called from
  `app/services/auth.py` **after** the account/token transaction commits.
- **`candidate-service`** — `app/services/notifications.py` defines the
  `Notifier` protocol (`notify_decline(account_id, message)`), today backed by
  `LoggingNotifier`, selected by `build_notifier(settings)` from the `NOTIFIER`
  config value, wired in `app/main.py` and called from
  `app/services/candidates.py` where the decline **commits first and then
  notifies**, with a notification failure logged and never rolling back the
  committed decline (Requirement 6.6).

This design adds a new implementation for each seam, backed by the shared
`Email_Capability`, selected by configuration, keeping the existing `Logging*`
implementation as the fallback/alternative. **No protocol signature changes.**

The one cross-service dependency this feature introduces is **candidate →
identity** for recipient resolution. `candidate-service` triggers the decline
by `account_id`, so it must resolve the recipient's deliverable email and
`Recipient_Locale` through `identity-service`'s published REST/OpenAPI contract
via a typed client in `candidate-service/app/clients/` — reusing the pattern of
the existing `IdentityClient` there (Requirement 8). `identity-service` already
holds the recipient email at the point it calls `send_verification` /
`send_password_reset`, so it performs no cross-service lookup.

Explicit stance carried throughout:

- **No sixth microservice.** The capability is shared code imported by the two
  Owning_Services; it is never deployed as a separate service (Requirement 10.1).
- **No business/domain logic or domain tables in `backend/shared/`.** The shared
  code renders and delivers exactly what it is handed; it decides no product
  state and owns no Owning_Service workflow (Requirements 1.6, 10.2, 10.3).
- **No AWS in this spec.** `LocalEmailSink` is the default and only built
  implementation; `SesEmailSender` is a documented configuration-only slot wired
  in by `infra-baseline` (spec 12). Nothing here provisions or contacts SES,
  SQS, CloudWatch, Sentry or any AWS resource (Requirements 2.6, 2.8, 11.*).

Key decisions made between alternatives:

- **Shared technical code, per-service bookkeeping.** The *interface, rendering,
  state model, idempotency and retry mechanics* are placed in `backend/shared/`
  as stateless/technical code. The *bookkeeping rows* (Delivery_Record,
  idempotency entries) are **not** placed in shared code and **not** in a new
  cross-service datastore. Each Owning_Service persists its own bookkeeping in
  **its own schema** using a shared technical SQLAlchemy **mixin** from
  `backend/shared/` (table definition only, no domain semantics), because a
  shared datastore would violate "no service accesses another service's DB" and
  shared domain tables are forbidden. For the local phase a process-local
  in-memory store is also offered behind the same interface for unit tests that
  run with no `DATABASE_URL`; the persistent mixin is used where the owning
  service already has a database session.
- **One narrow send operation selected by one config value at startup**,
  mirroring identity's `build_auth_provider` and candidate's `build_notifier`.
  An absent or unknown selector fails startup with a message naming the key.
- **Idempotency key derived per trigger kind**, so resend-verification is a
  *distinct* message (Requirement 3.4) while a retried transient failure reuses
  the *same* key (Requirements 9.4, 9.5).
- **Templates as shared technical assets with typed template data**, using the
  Python standard library (`string.Template`) so no user-facing string is
  hardcoded in business logic and no new runtime dependency is introduced.

New dependencies (all permissive-licensed, no AGPL):

- **Hypothesis** (MPL-2.0, permissive) — property-based tests only; already the
  choice in both sibling designs.
- No new **runtime** dependency. The `LocalEmailSink` uses the standard-library
  `email`/`smtplib` modules; templating uses the standard-library
  `string.Template`. `httpx` (BSD-3-Clause) is already a runtime dependency of
  `candidate-service` for its `IdentityClient` and is reused for locale/email
  resolution.

## Architecture

The `Email_Capability` is an **installable uv package** rooted at
`backend/shared/` (the bare `backend/shared/email/` directory established in
tasks 1–8 is promoted to a proper distribution — see
"Shared Package Consumption and Build" below). It exposes one interface, two
implementations (one built now, one documented), a template renderer, a
delivery/idempotency/retry engine, and a logging-sink seam. The **two consuming
services** (`identity-service`, `candidate-service`) declare a uv path
dependency on it, build against it locally and in Docker, and adapt their
existing notification protocol to it. The other three services (job,
application, ai-matching) do **not** depend on it and are entirely unaffected.
The shared code remains a **library vendored into each consuming image**, never
a sixth running service (Requirement 10.1).

```mermaid
graph TD
    subgraph shared[backend/shared — installable uv package, technical code, NO domain logic]
        IFACE{{EmailSender interface<br/>one send operation}}
        ENGINE[DeliveryEngine<br/>state machine + idempotency + bounded retry]
        REND[TemplateRenderer<br/>en/ar/he + Default_Locale en + RTL]
        MIXIN[DeliveryRecord / Idempotency mixins<br/>technical table defs only]
        LOGSINK[logging sink abstraction<br/>local now; CloudWatch/Sentry later]
        IFACE -.selected at startup.-> LOCAL[LocalEmailSink<br/>console / local SMTP sink<br/>default, no AWS]
        IFACE -.future, config-only.-> SES[SesEmailSender<br/>documented slot]
        ENGINE --> IFACE
        ENGINE --> REND
        ENGINE --> LOGSINK
    end

    subgraph identity[identity-service — Owning_Service]
        IAUTH[app/services/auth.py<br/>commits, THEN notifies]
        INOTIF[app/services/notifications.py<br/>TokenNotifier protocol UNCHANGED]
        IADAPT[EmailTokenNotifier adapter<br/>token+email -> prepared message]
        IBOOK[(identity schema<br/>delivery/idempotency rows<br/>via shared mixin)]
        IAUTH --> INOTIF
        INOTIF -.config: TOKEN_NOTIFIER=email.-> IADAPT
        INOTIF -.fallback.-> ILOG[LoggingTokenNotifier]
        IADAPT --> ENGINE
        ENGINE --> IBOOK
    end

    subgraph candidate[candidate-service — Owning_Service]
        CSVC[app/services/candidates.py<br/>decline commits, THEN notifies]
        CNOTIF[app/services/notifications.py<br/>Notifier protocol UNCHANGED]
        CADAPT[EmailDeclineNotifier adapter<br/>account_id+message -> prepared message]
        CREC[app/clients/identity.py<br/>resolve email + locale]
        CBOOK[(candidate schema<br/>delivery/idempotency rows<br/>via shared mixin)]
        CSVC --> CNOTIF
        CNOTIF -.config: NOTIFIER=email.-> CADAPT
        CNOTIF -.fallback.-> CLOG[LoggingNotifier]
        CADAPT --> CREC
        CADAPT --> ENGINE
        ENGINE --> CBOOK
    end

    CREC -->|REST/OpenAPI contract<br/>email + preferred_locale| IDAPI[identity-service<br/>published contract]
    IDAPI --- IDDB[(identity DB<br/>NOT accessed directly)]

    SES -.NOT built here.-> AWS[AWS SES<br/>out of scope, infra-baseline]

    style SES stroke-dasharray: 5 5
    style AWS stroke-dasharray: 5 5
    style IDDB stroke-dasharray: 5 5
```

Because this feature touches more than one service, the following are documented
explicitly per `AGENTS.md` and the roadmap rules.

**Owning service(s).** `identity-service` owns the verification and
password-reset notification workflows; `candidate-service` owns the decline
notification workflow. Neither ownership moves. `backend/shared/email` is
technical code owned by no single service and deployed inside each.

**Cross-service API/contract consumed (candidate → identity).** The decline flow
is addressed by `account_id`, so `candidate-service` resolves the recipient
through `identity-service`'s published contract via a typed client in
`candidate-service/app/clients/`. The field(s) consumed are the account's
**deliverable email address** and its **`preferred_locale`** (one of `en`,
`ar`, `he`). Today `identity-service`'s `AccountRead` exposes `email` and `role`
but no locale; this design specifies a small **additive** contract change owned
by `identity-service`: add a `preferred_locale` field to its account
representation (default `en`) and expose an account-resolution read the client
can call by `account_id`. The contract is addressed by a configured base URL;
no internal address is ever placed in a response returned to the Frontend
(Requirement 8.5). `identity-service`'s own flows already hold the email at the
call site and consume no contract.

**Data ownership.** Each Owning_Service owns its own Email_Capability
bookkeeping (Delivery_Record rows and idempotency entries) **in its own
schema**, declared from a shared technical mixin in `backend/shared/email`. The
shared code owns **no** cross-service datastore and **no** domain tables. No
service reads or writes another service's database (Requirements 8.2, 10.4).

**Failure/error behavior.** Rendering/validation errors are raised before any
`Send_Attempt`. Transient send failures are retried up to `Max_Attempts`, then
become terminal `Failed`. An unresolved recipient address is a terminal `Failed`
with no `Send_Attempt`. In every case the failure runs **after** the owning
transaction committed and has no handle to it, so it never rolls back the
committed business state (Requirements 6.6, 8.3, 10.5).

**Integration testing strategy.** A shared interface-conformance suite runs
against `LocalEmailSink` (and later `SesEmailSender`) so both satisfy the same
contract. A candidate↔identity contract test exercises the typed client against
`identity-service`'s OpenAPI shape for email+locale resolution. End-to-end
tests drive each of the three flows through the owning service to the
`LocalEmailSink` and assert the recorded message and `Delivery_State`, running
entirely locally with no AWS and no real email.

## Shared Package Consumption and Build

Tasks 1–8 placed the Email_Capability code under `backend/shared/email/` but
never defined **how** a consuming service obtains and builds against it.
`backend/shared/` today is a bare directory (`__init__.py`, `README.md`, and
`email/`) with **no `pyproject.toml`** — it is not yet installable, so a
consuming service cannot declare a dependency on it, `uv sync` cannot resolve
it, and the Docker build cannot vendor it. This section closes that gap. It is
approved together with this edit (the document stays `approved`).

The decision — approved — is to make `backend/shared/` a small **installable uv
package** for genuinely cross-cutting **technical** notification code and
contracts, consumed by `identity-service` and `candidate-service` only.

### Supersedes (scoped override of microservices-foundation)

The `microservices-foundation` design decided that "`backend/shared/` is
reserved and unused … No service declares a uv path dependency on it … This
keeps every service Docker build context self-contained (Requirement 7.2)",
with each image built "from its own directory with no sibling or `shared/` path
in the build context".

This design **supersedes that decision for the two consuming services only**
(`identity-service`, `candidate-service`): each declares a uv path dependency on
the shared package and builds with a context that includes `backend/shared/`.
The other three services (`job-service`, `application-service`,
`ai-matching-service`) keep the `microservices-foundation` own-directory-only
build context unchanged, and nothing in them depends on shared.

This remains consistent with independent deployability because the dependency is
a **compile-time/library** dependency vendored into each consuming image, not a
shared runtime process or a shared datastore. Each consuming image still
contains exactly one service plus the shared technical library and **no other
service's source**; each service still builds, tests and deploys on its own.
`microservices-foundation` itself anticipated this: `backend/shared/` was kept
"for future cross-cutting *technical* code introduced by later specs", and the
`README.md` boundary ("Wiring a service to this package requires an approved
spec that names it") is satisfied by this spec naming the two services.

### What is ALLOWED inside the shared package

Genuinely cross-cutting **technical** notification code and contracts only:

- the `EmailSender` interface (Email_Sender_Interface);
- the value objects `PreparedMessage` and `RenderedMessage`;
- the `TemplateRenderer` and the per-template `en/ar/he` template assets;
- the `DeliveryEngine` (state machine + idempotency + bounded retry);
- the `DeliveryState` value and `DeliveryStatus` enum;
- the `DeliveryStore` protocol and its in-memory implementation;
- the `DeliveryRecordMixin` **table-shape-only** declarative mixin (columns,
  types, indexes — no `Base`, no table name bound here);
- the `DeliveryLogSink` observability abstraction;
- `EmailSettings` (typed config for the capability);
- the documented `SesEmailSender` slot (not implemented here).

### What is FORBIDDEN inside the shared package

Restated as a hard boundary, consistent with `backend/shared/README.md`:

- NO service's domain models/entities;
- NO repositories;
- NO business or domain rules;
- NO service-owned data or state;
- NO ORM declarative `Base`;
- NO concrete per-service tables (the mixin defines **table shape only**; each
  service maps it onto its OWN `Base`/schema and owns the resulting table and
  its Alembic revision);
- NO service's internal Pydantic schemas;
- NO cross-service database access.

This preserves Requirements 1.6, 10.2 and 10.4: the shared code is technical,
owns no domain state and touches no service's database.

### Package structure and `pyproject.toml`

The bare `backend/shared/email` tree is promoted to a proper distribution. The
import path is kept stable as **`shared.email`** (import name `shared`): the code
written in tasks 1–8 already imports `shared.email.*`, so keeping that import
root means **no source rename and no churn across the ~8 completed tasks** — only
packaging metadata is added. The distribution name is `hasoub-shared-notifications`
(dashes for the distribution, `shared` for the import package).

Layout:

```
backend/shared/
├── pyproject.toml            # NEW: makes this an installable uv package
├── README.md                 # existing boundary doc (unchanged in intent)
└── shared/
    └── email/
        ├── __init__.py
        ├── interface.py
        ├── messages.py
        ├── templates.py
        ├── templates/<template_id>/{en,ar,he}.*
        ├── engine.py
        ├── store.py
        ├── models.py          # DeliveryRecordMixin (table shape only)
        ├── observability.py
        ├── settings.py        # EmailSettings
        └── senders/{__init__.py,local.py,ses.py}
```

> Promotion note: the current files live directly under `backend/shared/email/`.
> Making them importable as `shared.email` under a src-style package is a
> one-time move of the existing `email/` tree under a `shared/` package dir (plus
> `backend/shared/shared/__init__.py`). No module is renamed and no import
> statement in consuming adapters changes.

`backend/shared/pyproject.toml` (sketch):

```toml
[project]
name = "hasoub-shared-notifications"
version = "0.1.0"
description = "Hasoub Talent Bridge shared transactional-email technical package"
readme = "README.md"
requires-python = ">=3.12,<3.13"
dependencies = [
    "sqlalchemy[asyncio]>=2",   # DeliveryRecordMixin is a SQLAlchemy declarative mixin
    "pydantic>=2",              # EmailSettings is a pydantic model
]
# Runtime delivery/templating use only the standard library
# (`email`, `smtplib`, `string.Template`) and add NO runtime dependency.

[dependency-groups]
dev = [
    "pytest",
    "pytest-asyncio",
    "ruff",
    "mypy",
    "hypothesis>=6.170.1",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["shared"]
```

Build backend: **hatchling** (MIT-licensed, permissively licensed, and the
default uv-compatible backend). No AGPL dependency is introduced; `sqlalchemy`
(MIT) and `pydantic` (MIT) are both already runtime dependencies of both
consuming services, so vendoring the shared package adds no new transitive
runtime license surface. The shared package carries its own dev group so it is
independently checkable with `ruff`/`mypy`/`pytest`/`hypothesis` from
`backend/shared/`.

> If `EmailSettings` is implemented without pydantic (plain dataclass +
> environment reads), the `pydantic` runtime dependency can be dropped, leaving
> `sqlalchemy` as the only non-stdlib runtime dependency. The mixin requires
> SQLAlchemy regardless.

### How consuming services declare the dependency

Each consuming service's `pyproject.toml` adds a dependency on the distribution
and a **per-service `[tool.uv.sources]` path entry** pointing at
`../../shared`. A per-service path source is chosen over a root `backend/`
uv workspace because:

- it changes **only the two consuming services** and leaves the other three
  `pyproject.toml`/`uv.lock` files and the repo root untouched (a workspace
  would pull all five services and `backend/shared` into one resolution and one
  root lock, contradicting `microservices-foundation`'s per-service isolation);
- CI already keys caching and the matrix per service directory with a
  per-service `uv.lock`; a path source keeps that model intact.

In `backend/services/candidate-service/pyproject.toml` and
`backend/services/identity-service/pyproject.toml`:

```toml
[project]
# ...
dependencies = [
    # existing deps ...
    "hasoub-shared-notifications",
]

[tool.uv.sources]
hasoub-shared-notifications = { path = "../../shared", editable = true }

[tool.uv]
package = false   # unchanged
```

The three non-consuming services add nothing and are unchanged.

### Local uv development

From a consuming service directory, `uv sync` resolves the path source,
installs `hasoub-shared-notifications` **editably** (so local edits under
`backend/shared/shared/email/` are picked up without reinstall), and records the
path dependency in that service's `uv.lock`. `uv run ...` then imports
`shared.email.*` normally. This resolution is purely local filesystem work: it
needs **no network and no AWS**, so local development and the test suite run with
the Local_Email_Sink and no credentials (Requirements 2.6, 11.2). The shared
package's own tests run from `backend/shared/` the same way.

### Docker build for the two consuming services

For the two consuming services the Docker **build context changes from the
service's own directory to `backend/`**, and the Dockerfile copies **only** that
service's directory plus `backend/shared/` — never a sibling service's source.
The staged `uv sync --frozen --no-install-project` dependency-cache layer is
preserved. Sketch for a consuming service (candidate shown; identity differs
only by port):

```dockerfile
# syntax=docker/dockerfile:1
# NOTE: build context is backend/ (not the service dir) for consuming services.
FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app

# Shared package first so the path source ../../shared resolves to /shared.
# Service lives at /app; ../../shared from /app/services/... maps to /shared.
COPY shared/ /shared/

# Only this service's lock + manifest for the cached dependency layer.
COPY services/candidate-service/pyproject.toml services/candidate-service/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# Only this service's source — NO sibling service directories enter the image.
COPY services/candidate-service/ ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

FROM python:3.12-slim AS runtime
ENV PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
RUN groupadd --system app && useradd --system --gid app --home-dir /app app
WORKDIR /app
COPY --from=builder --chown=app:app /app /app
COPY --from=builder --chown=app:app /shared /shared
USER app
EXPOSE 8002
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002"]
```

Only `shared/` and `services/<this-service>/` are copied, so **no sibling
service source ever enters the image** and the independent-image guarantee
holds. (The exact directory arithmetic for the `../../shared` path source is an
implementation detail of the build task; the invariant it must satisfy is: the
shared package resolvable, this service's source present, no other service's
source present.)

### Build-context change and `.dockerignore`

- **Build context:** YES for the two consuming services — it moves from the
  service directory to `backend/` so the Dockerfile can reach `shared/`. NO for
  the other three services (they keep their own-directory context from
  `microservices-foundation`).
- **Dockerfile path / invocation:** because the context is now `backend/`, the
  build must pass the Dockerfile path explicitly, e.g.
  `docker build -f services/candidate-service/Dockerfile -t candidate-service .`
  run from `backend/` (and the equivalent `build.context: ./backend` +
  `build.dockerfile: services/candidate-service/Dockerfile` in any compose
  file). The three non-consuming services keep their existing context and
  invocation.
- **`.dockerignore` at `backend/`:** a context-root `backend/.dockerignore`
  excludes sibling services and noise so the larger context stays small and no
  unintended source is copyable, e.g.:

  ```
  services/job-service
  services/application-service
  services/ai-matching-service
  **/.venv
  **/.git
  **/.env
  **/__pycache__
  **/*.pyc
  **/.pytest_cache
  **/.mypy_cache
  **/.ruff_cache
  **/tests
  ```

  The two consuming services' existing per-directory `.dockerignore` content is
  folded in (its patterns still apply under the larger context). Only
  `shared/` and the one consuming service's directory remain copyable.

### CI detection and fan-out

The existing `changes` paths-filter already maps `backend/shared/**` to an
`all-services` fan-out. This design **narrows that fan-out to the two consuming
services** and **adds a dedicated shared job**, because only identity and
candidate now depend on shared and a shared change must not silently break a
consumer:

- A change under `backend/shared/**` triggers the Backend Check Chain for
  `identity-service` **and** `candidate-service` (so a shared change that breaks
  a consumer fails that consumer's CI), and triggers a new `shared` job that
  runs `uv run ruff check . && ruff format --check . && mypy . && pytest -q`
  from `backend/shared/` (so the library is checked on its own, independent of
  any consumer).
- A change under `backend/shared/**` no longer fans out to `job-service`,
  `application-service` or `ai-matching-service`, since none of them depends on
  shared — fanning out to them would be noise. (Repo-wide tooling changes —
  `.github/workflows/ci.yml`, `backend/.python-version` — keep their existing
  all-five fan-out.)
- `cache-dependency-glob` stays per service
  (`backend/services/<svc>/uv.lock`). Each consuming service's `uv.lock` now
  records the `../../shared` path dependency, so the lock changes whenever the
  path wiring changes and the cache key is invalidated correctly. The new
  `shared` job keys its cache on `backend/shared/uv.lock`.

This keeps the invariant "a shared change can't silently break a consumer" while
removing fan-out to services that genuinely do not depend on shared.

### Independent deployment preserved

Each consuming image contains exactly one service plus the shared technical
library — no other service's source, no shared database, no shared runtime
process. Each service remains independently buildable, testable and deployable.
The shared package is a compile-time/library dependency **vendored into each
consuming image**, not a sixth running service (Requirement 10.1). The three
non-consuming services are entirely unaffected: same `pyproject.toml`, same
`uv.lock`, same own-directory Docker build context, no dependency on shared.

## Components and Interfaces

### EmailSender interface (the Email_Sender_Interface)

- **Responsibility:** The single, narrow abstraction through which every
  Owning_Service hands a prepared message to the capability. Exactly one send
  operation; no provider-specific surface; no bulk/marketing operation
  (Requirements 1.2, 2.1, 1.5).
- **Location:** `backend/shared/email/interface.py`
- **Interface (sketch):**

```python
from typing import Protocol

class EmailSender(Protocol):
    name: str
    async def send(self, message: "RenderedMessage") -> "SendOutcome":
        """Hand one rendered transactional message to the active implementation.
        Returns an accepted/sent/transient-failure/terminal-failure outcome;
        never raises for a transient delivery problem (the engine decides retry).
        """
        ...
```

### RenderedMessage and PreparedMessage (value objects)

- **Responsibility:** `PreparedMessage` is what an adapter builds from
  owned data (recipient address, template id, typed template data, locale,
  idempotency key, correlation reference, optional actor). `RenderedMessage` is
  what the renderer produces (subject, body, layout direction, embedded
  links/tokens preserved exactly). No user-facing string lives outside the
  template (Requirements 1.1, 7.4, 7.6).
- **Location:** `backend/shared/email/messages.py`

```python
from dataclasses import dataclass
from typing import Mapping

Locale = str  # validated against {"en", "ar", "he"}; else Default_Locale "en"

@dataclass(frozen=True)
class PreparedMessage:
    recipient_email: str | None   # None only for account-addressed triggers pre-resolution
    template_id: str
    data: Mapping[str, str]       # typed template data; no hardcoded display strings
    locale: Locale | None
    idempotency_key: str
    correlation_ref: str          # ties the send to the triggering event
    actor_id: str | None = None   # acting actor where the trigger carries one

@dataclass(frozen=True)
class RenderedMessage:
    recipient_email: str
    subject: str
    body: str
    direction: str                # "ltr" or "rtl"
    idempotency_key: str
    correlation_ref: str
    actor_id: str | None
```

### LocalEmailSink (default implementation)

- **Responsibility:** Capture and record every outbound `RenderedMessage`
  in-process / against a local sink (console or a local SMTP sink via
  stdlib `smtplib`) so it is inspectable locally, without opening any AWS
  connection and without sending real email (Requirements 2.3, 11.1, 11.4).
- **Location:** `backend/shared/email/senders/local.py`
- **Interface:** implements `EmailSender`; exposes a `recorded` accessor for
  tests to inspect captured messages and their outcomes.

### SesEmailSender (documented future slot, not implemented here)

- **Responsibility:** Documented slot only. Would deliver through Amazon SES and
  map SES accept/throttle responses onto the same `SendOutcome` shape.
- **Location:** `backend/shared/email/senders/ses.py` (created in spec 12).
- **Why the interface stays stable:** callers use only `EmailSender.send`.
  Switching `EMAIL_SENDER=ses` is a configuration change; the `RenderedMessage`
  contract, templates and owning business logic are unchanged (Requirements 2.5,
  2.8, 11.5).

### build_email_sender (startup selector)

- **Responsibility:** Return exactly one `EmailSender` for the process lifetime,
  chosen by a single configuration value. An absent or unknown value raises at
  startup with a message naming the key, leaving no send operation reachable
  (Requirements 2.2, 2.4). `local` is the default so local dev is never blocked
  (Requirement 2.6).
- **Location:** `backend/shared/email/senders/__init__.py`

```python
def build_email_sender(settings: "EmailSettings") -> EmailSender:
    if settings.email_sender == "local":
        return LocalEmailSink(...)
    if settings.email_sender == "ses":
        raise ValueError("EMAIL_SENDER 'ses' is reserved for infra-baseline (spec 12)")
    raise ValueError(
        f"Unknown EMAIL_SENDER {settings.email_sender!r}; supported: 'local'"
    )
```

### TemplateRenderer

- **Responsibility:** Select the template language by `Recipient_Locale` with
  the `Default_Locale` `en` fallback, render subject+body from typed data using
  `string.Template`, set `direction` to `rtl` for `ar`/`he` and `ltr` for `en`,
  and embed links/tokens so the value is preserved exactly and safely. Rejects an
  unknown template id with an error naming it (Requirements 1.4, 7.1–7.6).
- **Location:** `backend/shared/email/templates.py` with per-template assets
  under `backend/shared/email/templates/<template_id>/{en,ar,he}.*`.
- **Interface (sketch):**

```python
class TemplateRenderer:
    def __init__(self, registry: "TemplateRegistry") -> None: ...
    def render(self, prepared: PreparedMessage) -> RenderedMessage:
        """Raises UnknownTemplateError(template_id) if the id is not registered.
        Falls back to Default_Locale 'en' when locale is absent/unsupported.
        """
        ...
```

Registered template ids for this spec: `verification`, `password_reset`,
`candidate_decline`.

### DeliveryEngine (state, idempotency, bounded retry)

- **Responsibility:** The orchestration between an adapter and the sender.
  Validates required fields (recipient email, template id, idempotency key)
  before any attempt; checks the idempotency store within the `Dedup_Window`;
  sets `Delivery_State` through `Queued → Accepted → Sent` or to terminal
  `Failed`; retries transient failures up to `Max_Attempts` preserving the key;
  writes a `Delivery_Record` per attempt via the logging-sink seam; never
  retains a plaintext token past a terminal state (Requirements 1.1, 1.3,
  6.1–6.7, 9.1–9.6, 12.1–12.5).
- **Location:** `backend/shared/email/engine.py`
- **Interface (sketch):**

```python
class DeliveryEngine:
    def __init__(self, *, sender: EmailSender, renderer: TemplateRenderer,
                 store: "DeliveryStore", log_sink: "DeliveryLogSink",
                 max_attempts: int, dedup_window_seconds: int) -> None: ...

    async def submit(self, prepared: PreparedMessage) -> "DeliveryState":
        """Validate -> dedup within window -> render -> attempt with bounded retry.
        Returns the resulting DeliveryState. Raises ValidationError /
        UnknownTemplateError only before any Send_Attempt. Never raises for a
        delivery failure (records terminal Failed instead), and never signals
        the caller to roll back.
        """
        ...
```

### DeliveryStore (bookkeeping seam) and shared mixin

- **Responsibility:** Persist delivery and idempotency records. Two
  implementations behind one protocol: an in-memory store for unit tests (no
  `DATABASE_URL`), and a SQLAlchemy-backed store that each Owning_Service wires
  to **its own** session/schema using the shared technical mixin. The shared
  code defines only the table shape; it owns no cross-service datastore
  (Requirements 10.2, 10.4, 9.3).
- **Location:** `backend/shared/email/store.py` (protocol + in-memory),
  `backend/shared/email/models.py` (declarative mixin).

```python
from typing import Protocol

class DeliveryStore(Protocol):
    async def find_active(self, idempotency_key: str, *, within_seconds: int
                          ) -> "DeliveryState | None": ...
    async def upsert(self, state: "DeliveryState") -> None: ...
```

### DeliveryLogSink (observability seam)

- **Responsibility:** Emit each `Delivery_Record` and log line to the Platform's
  **local logging sink** in phase 2, so CloudWatch/Sentry are wired later by
  `infra-baseline` with no change to logging calls. Never logs a plaintext
  token outside the dev reveal path; never logs sensitive body content when the
  active sender is not the `LocalEmailSink`; excludes `Internal_Content`
  entirely (Requirements 12.2, 12.3, 12.4, 12.6).
- **Location:** `backend/shared/email/observability.py`

### identity adapter — EmailTokenNotifier

- **Responsibility:** A new `TokenNotifier` implementation (signature
  unchanged) that maps the owned `email` + `token` into a `PreparedMessage` and
  submits it through the `DeliveryEngine`. `send_verification` builds the
  `verification` template message with a fresh, per-event idempotency key;
  `send_password_reset` builds the `password_reset` message and performs **no**
  account-existence check so identity's non-disclosure holds (Requirements 3.1,
  3.4, 4.1, 4.4). Kept alongside `LoggingTokenNotifier`; selected by config.
- **Location:** `backend/services/identity-service/app/services/notifications.py`
  (new class in the same module) + wiring in `app/main.py`.

```python
class EmailTokenNotifier:  # implements the existing TokenNotifier protocol
    def __init__(self, engine: DeliveryEngine, *, link_base_url: str) -> None: ...

    async def send_verification(self, *, email: str, token: str) -> None:
        prepared = PreparedMessage(
            recipient_email=email, template_id="verification",
            data={"verify_url": f"{self._base}/verify-email?token={token}"},
            locale=None, idempotency_key=f"verify:{email}:{token}",
            correlation_ref=f"verify:{token[:8]}",
        )
        await self._engine.submit(prepared)

    async def send_password_reset(self, *, email: str, token: str) -> None:
        prepared = PreparedMessage(
            recipient_email=email, template_id="password_reset",
            data={"reset_url": f"{self._base}/reset-password?token={token}"},
            locale=None, idempotency_key=f"reset:{token}",
            correlation_ref=f"reset:{token[:8]}",
        )
        await self._engine.submit(prepared)
```

Idempotency-key derivation makes a resend (new `token`) a distinct message
(Requirement 3.4), while a retried transient failure keeps the same key inside
the engine (Requirements 9.4, 9.5). The locale is left `None` for identity
flows until identity carries a per-account locale; the engine then applies the
`en` default (Requirement 7.3).

### candidate adapter — EmailDeclineNotifier

- **Responsibility:** A new `Notifier` implementation (signature unchanged) that
  resolves the recipient's email + `Recipient_Locale` from `identity-service`
  through the typed client, maps `account_id` + `message` into a
  `candidate_decline` `PreparedMessage` carrying **only** the `Decline_Message`,
  and submits it. If the address cannot be resolved, it records a terminal
  `Failed` with no `Send_Attempt` and never rolls back the committed decline
  (Requirements 5.1–5.5, 8.1, 8.3, 8.4). Kept alongside `LoggingNotifier`;
  selected by `NOTIFIER`.
- **Location:** `backend/services/candidate-service/app/services/notifications.py`
  (new class in the same module) + wiring in `app/main.py`.

```python
class EmailDeclineNotifier:  # implements the existing Notifier protocol
    def __init__(self, engine: DeliveryEngine, recipients: "RecipientResolver") -> None: ...

    async def notify_decline(self, *, account_id: str, message: str) -> None:
        resolved = await self._recipients.resolve(account_id)  # email + locale, or None
        prepared = PreparedMessage(
            recipient_email=resolved.email if resolved else None,
            template_id="candidate_decline",
            data={"decline_message": message},   # ONLY the Decline_Message
            locale=resolved.locale if resolved else None,
            idempotency_key=f"decline:{account_id}:{sha256(message)}",
            correlation_ref=f"decline:{account_id}",
            actor_id=None,
        )
        await self._engine.submit(prepared)      # engine -> terminal Failed if email is None
```

### RecipientResolver / IdentityClient extension (candidate side)

- **Responsibility:** Resolve a deliverable email address and `Recipient_Locale`
  for an `account_id` through `identity-service`'s published contract, in the
  caller's `app/clients/`. Extends the existing `IdentityClient` with an
  account-resolution read; never touches identity's database (Requirements 8.1,
  8.2).
- **Location:** `backend/services/candidate-service/app/clients/identity.py`
  (extended) + a thin `RecipientResolver` wrapper.

```python
@dataclass(frozen=True)
class ResolvedRecipient:
    email: str
    locale: str   # one of en/ar/he; defaults to "en" when identity omits it

class RecipientResolver(Protocol):
    async def resolve(self, account_id: str) -> ResolvedRecipient | None: ...
    # None when the address cannot be resolved -> terminal Failed, no attempt (R8.3)
```

## Data Models

### Delivery_State (value, in process)

```python
import enum
from dataclasses import dataclass
from datetime import datetime

class DeliveryStatus(str, enum.Enum):
    QUEUED = "Queued"
    ACCEPTED = "Accepted"
    SENT = "Sent"
    FAILED = "Failed"

@dataclass
class DeliveryState:
    idempotency_key: str
    status: DeliveryStatus
    attempts: int
    correlation_ref: str
    created_at: datetime
    updated_at: datetime
    # No plaintext token field: tokens live only inside the body during the one
    # delivery and are not retained once status is terminal (R3.3, R4.3, R12.2).
```

### Shared technical mixin → per-service tables

The shared package defines the table shape as a declarative **mixin only**; each
Owning_Service maps it onto **its own** `Base`/schema and generates **one**
Alembic revision per schema-changing task in that service's `alembic/versions/`
(per `structure.md`). No shared cross-service table is created.

```python
# backend/shared/email/models.py  (technical mixin; no domain fields, no Base)
class DeliveryRecordMixin:
    id: Mapped[UUID]                 # PK
    idempotency_key: Mapped[str]     # indexed; dedup within Dedup_Window
    status: Mapped[DeliveryStatus]   # one of the four (R6.1)
    attempts: Mapped[int]            # bounded by Max_Attempts (R9.4)
    template_id: Mapped[str]
    recipient_ref: Mapped[str]       # minimized recipient reference (R12.5)
    correlation_ref: Mapped[str]     # ties to the triggering event (R12.1)
    actor_id: Mapped[str | None]     # where the trigger carries an actor (R12.1)
    outcome: Mapped[str | None]      # last attempt outcome summary; no secret body
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    # NEVER stores a plaintext verification/reset token (R12.2) or any
    # Internal_Content (R12.4). PII is minimized to what audit requires (R12.5).

# identity-service/app/models/email_delivery.py
class EmailDeliveryRecord(IdentityBase, DeliveryRecordMixin): ...

# candidate-service/app/models/email_delivery.py
class EmailDeliveryRecord(CandidateBase, DeliveryRecordMixin): ...
```

For unit tests with no `DATABASE_URL`, the in-memory `DeliveryStore` backs the
same behavior, so the capability's logic is tested with no database (per
`tech.md`).

### identity-service contract extension (additive)

`identity-service` adds a non-breaking `preferred_locale` field to its account
representation (`AccountRead`), defaulting to `en`, and exposes an
account-resolution read the candidate client calls by `account_id` to obtain
`email` + `preferred_locale`. This is owned and migrated by `identity-service`
(its own Alembic revision) and consumed read-only by `candidate-service`.

### Shared package wiring (not data; see "Shared Package Consumption and Build")

The shared code ships as the installable uv package `hasoub-shared-notifications`
(import root `shared.email`) under `backend/shared/`. Each consuming service wires
it with a per-service `[tool.uv.sources]` path entry pointing at `../../shared`;
the three non-consuming services declare nothing. This is build/packaging wiring
only — it introduces **no new runtime configuration key** and does **not** change
any `.env.example` (`.env.example` is unaffected by packaging). The configuration
keys below are unchanged by the packaging decision.

### New configuration keys (documented in each owning `.env.example`)

Shared keys (read by both Owning_Services for the capability):

| Key | Purpose | Local default / placeholder |
|-----|---------|-----------------------------|
| `EMAIL_SENDER` | selects the Email_Sender_Implementation | `local` |
| `EMAIL_DEDUP_WINDOW_SECONDS` | Dedup_Window span | `600` |
| `EMAIL_MAX_ATTEMPTS` | Max_Attempts bound | `3` |
| `EMAIL_LINK_BASE_URL` | base URL for links embedded in messages | `http://localhost:5173` |
| `EMAIL_LOCAL_SINK_MODE` | `console` or `smtp` for the local sink | `console` |
| `EMAIL_LOCAL_SMTP_URL` | local SMTP sink address when mode=`smtp` | `smtp://localhost:1025` |

identity-service selector (alongside the existing dev-reveal setting):

| Key | Purpose | Local default |
|-----|---------|---------------|
| `TOKEN_NOTIFIER` | `logging` (dev reveal) or `email` | `logging` |

candidate-service (existing selector + resolution target):

| Key | Purpose | Local default |
|-----|---------|---------------|
| `NOTIFIER` | `logging` or `email` | `logging` |
| `IDENTITY_SERVICE_BASE_URL` | identity contract base URL (already present) | `http://localhost:8001` |

No key's absence blocks local development: `EMAIL_SENDER` defaults to `local`
and there is **no AWS key block** for local dev (Requirements 2.6, 2.7). Every
key has a non-secret `.env.example` placeholder; no secret is committed.

## Error Handling

The capability distinguishes errors raised **before** any `Send_Attempt`
(validation, unknown template, unresolved recipient) from delivery **failures**
during attempts (transient vs terminal). Only pre-attempt errors are raised to
the adapter; delivery failures are recorded as `Delivery_State`, never surfaced
as a rollback signal. Every failure path runs after the owning transaction has
committed and holds no handle to it, so the committed state is never undone.

| Situation | Detection | Response | Requirement |
|-----------|-----------|----------|-------------|
| Missing recipient email / template id / idempotency key | pre-attempt validation | reject naming each missing field; no Send_Attempt | 1.3 |
| Unknown template id | registry lookup miss | reject naming the unknown template; no Send_Attempt | 1.4 |
| Absent/unknown `EMAIL_SENDER` | startup selector | fail startup naming the key; no send operation reachable | 2.4 |
| Transient send failure, attempts < Max_Attempts | sender outcome | keep non-terminal state; schedule another attempt with the same key | 6.4, 9.4, 9.5 |
| Attempts reach Max_Attempts without handoff | attempt counter | set terminal `Failed`; record the terminal failure | 6.5 |
| Any render/attempt/transition failure | engine | never roll back the committed owning transaction | 6.6, 10.5 |
| Terminal `Sent`/`Failed` reached | state check | final; no further attempt except a new trigger with a distinct key | 6.7 |
| Candidate recipient address unresolved | resolver returns None | no Send_Attempt; terminal `Failed`; committed decline unchanged | 8.3 |
| Recipient locale unresolved/unsupported | renderer | render in Default_Locale `en` | 7.3, 8.4 |
| Password-reset for a possibly-unknown address | capability performs no lookup | send exactly what identity handed; non-disclosure preserved | 4.4 |
| Duplicate trigger, same key within Dedup_Window | idempotency store | treat as duplicate; at most one recipient-visible email | 9.1, 9.2 |
| Plaintext token in a record/log (sender off dev-reveal) | logging sink guard | excluded from records and logs | 12.2 |
| Sensitive body with a non-local sender | logging sink guard | body not logged | 12.3 |
| Internal_Content in a candidate message/record/log | adapter + sink | excluded everywhere | 5.2, 5.3, 12.4 |

The packaging decision adds one failure mode, and it is **build-time, not
runtime**: if the shared package is not resolvable (missing/renamed
`backend/shared/pyproject.toml`, a broken `../../shared` path source, or the
shared tree absent from the Docker build context), `uv sync` fails during local
setup, CI or image build and the service never starts. This is caught before any
request is served, so it is not a delivery failure and never interacts with a
committed transaction. The runtime error table above is unchanged.

## Testing Strategy

Property-based testing **is** appropriate here: the renderer, the delivery/
idempotency/retry engine, locale selection, exact token embedding and the state
lifecycle are pure-ish logic with large input spaces and clear "for all"
statements. Architectural and environment facts (no sixth service, no AWS
connection, import boundaries, RTL layout, config defaults) are better covered
by example, integration and smoke tests, as the sibling designs do.

**Dual approach.**

- **Unit tests (no DB):** the renderer, the selector, the in-memory
  `DeliveryStore`, and each adapter's message construction. Run with no
  `DATABASE_URL`.
- **Interface-contract tests:** a single parametrized conformance suite that
  every `EmailSender` implementation must satisfy, so `LocalEmailSink` now and
  `SesEmailSender` later validate the identical contract (Requirements 2.5,
  11.5).
- **Integration / contract tests:** the candidate `RecipientResolver` against
  `identity-service`'s OpenAPI shape for email+locale; end-to-end
  verification/reset/decline through the owning service to the `LocalEmailSink`,
  asserting recorded message + `Delivery_State` (Requirement 11.4). Marked and
  skipped when `DATABASE_URL` is unset, per `tech.md`.
- **Smoke tests:** full suite with AWS env unset passes and opens no AWS/SMTP
  network connection (Requirements 2.6, 11.2, 11.3); shared package imports no
  owning-service domain modules and owns no domain table (Requirements 1.6,
  10.1, 10.2, 10.4); logging routes through the shared sink abstraction
  (Requirement 12.6).
- **Shared package self-checks:** the `hasoub-shared-notifications` package runs
  its own `ruff`/`mypy`/`pytest`/`hypothesis` from `backend/shared/` (its own CI
  job), so the library is validated independently of any consumer. CI also runs
  both consuming services' check chains on any `backend/shared/**` change so a
  shared change cannot silently break identity or candidate (see
  "Shared Package Consumption and Build"). These run entirely locally with no
  AWS and no network beyond the local filesystem path source.

**Property-test configuration.** A property-based testing library (Hypothesis)
is used; property tests are **not** hand-rolled. Each property test runs a
minimum of **100 iterations** and is tagged
`# Feature: transactional-email, Property {number}: {property_text}`. Each
correctness property is implemented by a **single** property-based test. No test
contacts AWS or sends real email.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all
valid executions of a system — essentially, a formal statement about what the
system should do. Properties serve as the bridge between human-readable
specifications and machine-verifiable correctness guarantees.*

The properties below were derived from the acceptance-criteria prework and
consolidated to remove redundancy (for example the exact-embedding property
covers both token kinds and all embedded links; the locale-selection property
covers verification, reset and decline; the lifecycle property covers the
Queued/Accepted/Sent entry transitions and terminal finality). Architectural
and environment facts — "no sixth microservice", "no AWS connection", RTL
layout, import boundaries, config defaults, the single-operation surface — are
covered by example, integration and smoke tests in the Testing Strategy instead,
since they do not express a useful "for all inputs" statement.

### Property 1: A valid send renders and hands off exactly one message

*For any* valid send request (recipient email, known template id, typed data,
locale, idempotency key), the capability produces a `Rendered_Message` and hands
exactly that message to the active `Email_Sender_Implementation` once.

**Validates: Requirements 1.1, 3.1, 4.1, 5.1**

### Property 2: Missing required fields and unknown templates are rejected with no Send_Attempt

*For any* send request that omits any of {recipient email, template id,
idempotency key}, or names a template id outside the registry, the capability
rejects it with an error naming each missing field or the unknown template and
performs no `Send_Attempt`.

**Validates: Requirements 1.3, 1.4**

### Property 3: Exactly one config-selected implementation; unknown/absent selector fails startup; swap preserves the contract

*For any* configuration selector value, if it names a known implementation the
process builds exactly that one `Email_Sender_Implementation` and every known
implementation satisfies the same `Email_Sender_Interface` contract; and *for
any* absent or unknown selector value, startup fails with an error naming the
configuration key and no send operation is reachable.

**Validates: Requirements 2.2, 2.4, 2.5**

### Property 4: Embedded tokens and links are preserved exactly

*For any* verification or reset token and *any* embedded link, the value placed
in the `Rendered_Message` equals the input exactly and is not altered, extended
or re-issued by the capability.

**Validates: Requirements 3.2, 4.2, 7.6**

### Property 5: Plaintext tokens are not retained past a terminal state and never logged outside dev reveal

*For any* verification or reset send, once the `Transactional_Email` reaches a
terminal `Sent` or `Failed` state, no plaintext token remains in any
`Delivery_Record`, store entry or log, and with the dev-reveal path off the
plaintext token appears in no record or log at all.

**Validates: Requirements 3.3, 4.3, 12.2**

### Property 6: Resend-verification is a distinct message delivering the new token

*For any* two verification events for the same recipient bearing newly issued
tokens, the capability derives distinct `Idempotency_Key`s and delivers the
newly issued token for each, so a resend produces its own recipient-visible
email.

**Validates: Requirements 3.4**

### Property 7: A decline carries only the Decline_Message and never Internal_Content

*For any* decline trigger — including ones that supply fields beyond the
`Decline_Message` — the `Rendered_Message` and every record and log contain only
the supplied `Decline_Message` and exclude every other supplied field and every
`Internal_Content` value.

**Validates: Requirements 5.2, 5.3, 12.4**

### Property 8: The capability sends only what it is given

*For any* send request, the delivered content is a function only of the supplied
template id and typed data (and the resolved recipient), and the capability adds
no trigger decision and no content the Owning_Service did not supply.

**Validates: Requirements 10.3, 4.4**

### Property 9: Delivery_State is always one of the four and terminal states are final

*For any* sequence of accept/fail events for a `Transactional_Email`, its
`Delivery_State` is always exactly one of `Queued`, `Accepted`, `Sent`,
`Failed`; it enters `Queued` on acceptance and advances to `Accepted` then
`Sent` on confirmed handoff; and once `Sent` or `Failed` it performs no further
`Send_Attempt` except under a new trigger bearing a distinct `Idempotency_Key`.

**Validates: Requirements 6.1, 6.2, 6.3, 6.7**

### Property 10: An email-path failure never rolls back the committed transaction

*For any* induced rendering, `Send_Attempt` or state-transition failure, the
originating Owning_Service's already-committed business state is unchanged and
is never made conditional on delivery success.

**Validates: Requirements 6.6, 10.5**

### Property 11: Locale selection matches the recipient with an en fallback

*For any* `Recipient_Locale` value, the rendered template language equals that
locale when it is one of `en`, `ar`, `he`, and is the `Default_Locale` `en` when
the locale is absent or unsupported.

**Validates: Requirements 7.2, 7.3, 3.5, 4.5, 5.5, 8.4**

### Property 12: Recipient resolution uses the contract; an unresolved address is terminal Failed with no rollback

*For any* account-addressed decline, the recipient's email and
`Recipient_Locale` are obtained through `identity-service`'s published contract
via the typed client (never its database); when the address cannot be resolved
the capability performs no `Send_Attempt`, records a terminal `Failed`, and
leaves the committed decline unchanged.

**Validates: Requirements 8.1, 8.3**

### Property 13: Idempotency bounds recipient-visible emails and preserves the key across bounded retries

*For any* set of trigger events, events sharing an `Idempotency_Key` within the
`Dedup_Window` produce at most one recipient-visible `Transactional_Email`,
distinct `Idempotency_Key`s each produce their own, and a transiently failing
send is retried up to `Max_Attempts` total attempts while preserving its key, so
retries never multiply recipient-visible emails.

**Validates: Requirements 9.1, 9.2, 9.4, 9.5, 9.6, 6.4, 6.5**

### Property 14: Every completed attempt records a minimal Delivery_Record

*For any* completed `Send_Attempt`, the capability records a `Delivery_Record`
carrying the attempt outcome, the resulting `Delivery_State`, a correlation
reference to the triggering event, a timestamp, and the acting actor where the
trigger carries one, while retaining no sensitive body with a non-local sender
and only the recipient data delivery and audit require.

**Validates: Requirements 12.1, 12.3, 12.5**

### Property 15: The local sink records every outbound message and state

*For any* send against the `LocalEmailSink`, the resulting `Rendered_Message`
and its `Delivery_State` are captured and inspectable locally, without sending
real email.

**Validates: Requirements 11.1, 11.4**

## Requirements Traceability

| Req | Sub-criteria | Covered by |
|-----|--------------|------------|
| 1 Reusable send capability | 1.1 | EmailSender + DeliveryEngine + TemplateRenderer; Property 1 |
| | 1.2 | EmailSender single-operation surface; example test |
| | 1.3, 1.4 | DeliveryEngine validation / registry; Property 2 |
| | 1.5 | interface surface (no bulk op); example test |
| | 1.6 | shared package has no domain logic; smoke/boundary test |
| 2 Configurable sender | 2.1 | sends only via EmailSender; smoke/import test |
| | 2.2, 2.4, 2.5 | build_email_sender; Property 3 |
| | 2.3 | LocalEmailSink in-process; integration test (no network) |
| | 2.6, 2.7 | `EMAIL_SENDER=local` default + `.env.example`; smoke test |
| | 2.8 | documented SesEmailSender slot; conformance (Property 3) |
| 3 Verification | 3.1 | EmailTokenNotifier.send_verification; Property 1 |
| | 3.2 | exact embedding; Property 4 |
| | 3.3 | no-retention-after-terminal; Property 5 |
| | 3.4 | per-event key; Property 6 |
| | 3.5 | locale selection; Property 11 |
| 4 Password reset | 4.1 | EmailTokenNotifier.send_password_reset; Property 1 |
| | 4.2 | exact embedding; Property 4 |
| | 4.3 | no-retention-after-terminal; Property 5 |
| | 4.4 | no account lookup in capability; Property 8 |
| | 4.5 | locale selection; Property 11 |
| 5 Decline | 5.1 | EmailDeclineNotifier; Property 1 |
| | 5.2, 5.3 | only Decline_Message; Property 7 |
| | 5.4 | RecipientResolver via contract; Property 12 |
| | 5.5 | locale selection; Property 11 |
| 6 States & durability | 6.1, 6.2, 6.3, 6.7 | DeliveryEngine state machine; Property 9 |
| | 6.4, 6.5 | bounded retry; Property 13 |
| | 6.6 | post-commit, no handle; Property 10 |
| 7 Localized templates | 7.1 | per-template en/ar/he assets; example test |
| | 7.2, 7.3 | locale selection; Property 11 |
| | 7.4 | templates only, typed data; smoke/boundary test |
| | 7.5 | RTL direction for ar/he; example test |
| | 7.6 | exact safe embedding; Property 4 |
| 8 Address/locale resolution | 8.1 | RecipientResolver/IdentityClient; Property 12 |
| | 8.2 | no identity DB access; smoke/import test |
| | 8.3 | unresolved → terminal Failed, no rollback; Property 12 |
| | 8.4 | en fallback; Property 11 |
| | 8.5 | base URL from config, not exposed; example test |
| 9 Idempotency & retries | 9.1, 9.2, 9.4, 9.5, 9.6 | DeliveryEngine idempotency+retry; Property 13 |
| | 9.3 | config defaults; example test |
| 10 Ownership boundary | 10.1 | shared code, no new service; smoke/structure test |
| | 10.2, 10.4 | no domain logic/tables, per-service bookkeeping; smoke test |
| | 10.3 | sends only supplied content; Property 8 |
| | 10.5 | durability; Property 10 |
| 11 Local dev/testing no AWS | 11.1, 11.4 | LocalEmailSink recording; Property 15 + integration test |
| | 11.2, 11.3 | suite passes with no AWS, no network; smoke test |
| | 11.5 | shared conformance suite; Property 3 + example test |
| 12 Privacy & observability | 12.1, 12.3, 12.5 | Delivery_Record fields + log guards; Property 14 |
| | 12.2 | no plaintext token in records/logs; Property 5 |
| | 12.4 | exclude Internal_Content; Property 7 |
| | 12.6 | shared logging sink abstraction; smoke test |

# Requirements Document

**Status:** approved (2026-11-26)

## Introduction

This feature puts Hasoub Talent Bridge on AWS. Specs 0 to 11 build and test the whole
platform locally, against a local Postgres and local stand-ins for every AWS service.
This spec provisions the cloud Environment those specs were written for, deploys the
five backend services and the SPA into it, and switches each local stand-in to its cloud
counterpart by configuration, without changing product behaviour.

It serves two people. The Platform_Maintainer (first Yazan and Almaza, later whoever at
HasoubLabs inherits the platform) needs an Environment that can be rebuilt from the
repository alone, deployed one service at a time, and operated without remembering what
someone once clicked in a console. The HL_Admin (Najwa, Rinan) and the Candidates and
Referrers who use the platform need what the PRD says in section 15: this is HL's
operational tool, not a demo, so it has daily backups, error monitoring and uptime
alerts, and it never exposes private candidate data to the wrong person.

The interfaces and their local implementations already exist and are selected by
configuration: the auth provider (spec 1), the email sender (spec 3), the object store and
the queue (specs 4, 8 and 10), the model and embedding clients (specs 4 and 10), and the
periodic triggers for reminders, job expiry and application sweeps (specs 5, 7 and 8).
This spec supplies the cloud implementation of each, the infrastructure they run on, and
the delivery pipeline. Everything is defined as code: no step depends on someone clicking
in a console.

### Scope boundaries

In scope:

- One cloud Environment for development and integration testing, defined entirely as
  code.
- Compute, database, storage, queue, secrets, logging and public entry for the five
  backend services and the SPA.
- The cloud implementations of the interfaces listed above, and the configuration that
  selects them.
- The deployment pipeline: build, publish, migrate and roll out each affected service.
- Operational basics: backups and a restore, logs, metrics, alerts and error tracking.
- Verifying that each cloud implementation behaves like its local counterpart.

Out of scope (see the end of this document): changes to product behaviour, a production
Environment, a custom domain until it is decided, and any new microservice.

### Dependencies and sequencing

`infra-baseline` is last. It needs specs 0 to 11 functional locally. Requirements and
design may be written earlier; provisioning starts only when the application is
functional locally and the Open Questions below have owners and answers.

## Glossary

- **Platform_Maintainer**: A person who deploys and operates the platform: first the
  project team, later HasoubLabs staff who inherit it.
- **Environment**: One complete, separate deployment of the platform in the cloud
  account, with its own network, database instance, storage, queues and configuration.
- **Infrastructure_Code**: The Terraform that defines every resource of an Environment.
  It lives in this repository.
- **Terraform_State**: Terraform's record of what exists in an Environment.
- **Service**: One of the five backend services (identity, candidate, job, application,
  ai-matching), deployed and scaled independently.
- **Worker**: A process that consumes background work for a Service, where that Service
  needs one.
- **Service_Image**: The container image of one Service, built from that Service's own
  directory.
- **Deployment**: The act of rolling a new Service_Image, or the SPA, out to an
  Environment, including that Service's database migrations.
- **Switch**: A configuration setting that selects the local or the cloud implementation
  of an interface (for example the queue kind or the model client kind).
- **Cloud_Implementation**: The implementation behind a Switch that uses a managed cloud
  service.
- **Local_Implementation**: The implementation behind a Switch that needs no cloud
  account, as built by specs 1 to 11.
- **Cloud_Account**: The account at the cloud provider that holds an Environment.
- **Pipeline**: The automated sequence, run from this repository, that checks, plans and
  deploys changes.
- **Integration_Checks**: The automated checks that run the flows of specs 1 to 11
  against an Environment.
- **Public_Origin**: The single address the browser talks to for both the SPA and every
  API call.
- **Internal_Route**: A path under `/internal/` that only another Service may call.
- **Service_Credential**: A key, token or password that one Service presents to another
  or to a managed service.
- **Bootstrap**: The one-time, privileged setup of a database (its role, its database and
  extensions) that a Service's own role is not allowed to perform.
- **Private_Candidate_Data**: CV files and their text, contact details, notes of either
  tier, and anything derived from them.
- **Health_Endpoints**: The `/health/live` and `/health/ready` endpoints every Service
  already exposes.

## Requirements

### Requirement 1

**User Story:** As a Platform_Maintainer, I want the whole Environment defined as code, so
that I can rebuild it, review a change to it and hand it over without relying on anyone's
memory.

#### Acceptance Criteria

1. WHEN the Infrastructure_Code is applied to an empty part of the Cloud_Account THEN THE
   Infrastructure_Code SHALL create the complete Environment with no manual step other
   than supplying the documented inputs.
2. WHEN a change to the Infrastructure_Code is proposed THEN THE Pipeline SHALL show the
   Platform_Maintainer what would be created, changed and destroyed before anything is
   applied.
3. IF two people apply changes at the same time THEN THE Terraform_State SHALL refuse the
   second one until the first has finished.
4. IF a resource in the Environment differs from the Infrastructure_Code THEN THE next
   plan SHALL report the difference.
5. THE Terraform_State SHALL be stored outside any one person's computer, encrypted, and
   versioned so that an earlier state can be recovered.
6. THE Infrastructure_Code SHALL tag every resource with the Environment name, the
   Service it belongs to where there is one, and the repository, so that its cost can be
   attributed.
7. THE repository SHALL contain no Service_Credential, state file or account identifier
   that is not meant to be public.

### Requirement 2

**User Story:** As a Platform_Maintainer, I want to deploy one Service at a time and undo
a bad deployment, so that a change to one Service never forces or endangers the others.

#### Acceptance Criteria

1. WHEN a change is merged that affects a Service THEN THE Pipeline SHALL build that
   Service's Service_Image, publish it, apply that Service's database migrations and roll
   it out, without redeploying Services the change does not affect.
2. WHEN a change is merged that affects only the SPA THEN THE Pipeline SHALL publish the
   SPA and make the new version visible at the Public_Origin without redeploying any
   Service.
3. WHEN a Service starts THEN THE Service SHALL report ready through its Health_Endpoints
   only after it can reach its database.
4. IF a new version of a Service does not become ready within a bounded time THEN THE
   Deployment SHALL leave the previous version serving and report the failure.
5. IF a database migration fails THEN THE Deployment SHALL stop before any new code
   serves traffic and report which migration failed.
6. WHEN a Platform_Maintainer asks for a Service to be rolled back to an earlier
   Service_Image THEN THE Pipeline SHALL do so without rebuilding it.
7. WHILE a Deployment of one Service is in progress THE other Services SHALL keep
   serving requests.
8. THE Pipeline SHALL record which commit is running in the Environment for each Service
   and for the SPA.

### Requirement 3

**User Story:** As a Platform_Maintainer, I want one managed database with a separate
database and a restricted role per Service, so that the data ownership the architecture
promises holds in the cloud too, and nothing is lost if a disk or a person fails.

#### Acceptance Criteria

1. THE Environment SHALL give each Service its own database and its own role that can
   reach only that database.
2. IF a Service's role tries to read or write another Service's database THEN THE
   database SHALL refuse the request.
3. THE Bootstrap SHALL create the pgvector extension in the ai-matching database.
4. THE role of a Service SHALL NOT be a superuser and SHALL NOT be able to create
   extensions.
5. THE database SHALL be reachable only from the Services and the Platform_Maintainer's
   documented access path, never from the public internet.
6. THE database SHALL encrypt its data at rest.
7. THE database SHALL refuse unencrypted connections.
8. THE Environment SHALL take a backup of the database every day.
9. THE Environment SHALL keep each backup for a documented period.
10. WHEN a backup is restored into a clean database THEN every Service SHALL pass its
   readiness check against it.
11. WHEN a backup is restored into a clean database THEN every Service's migrations SHALL
   report no pending change.
12. IF a backup fails THEN THE Environment SHALL alert the Platform_Maintainer.

### Requirement 4

**User Story:** As a Platform_Maintainer, I want each local stand-in replaced by its cloud
counterpart through configuration alone, so that the code that was tested locally is the
code that runs in the cloud.

#### Acceptance Criteria

1. WHERE the auth provider Switch selects the cloud implementation THE identity Service
   SHALL authenticate users against a single managed user pool with one group for each of
   the three roles (HL_Admin, Candidate, Referrer).
2. WHERE the email Switch selects the cloud implementation THE Services that send email
   SHALL send through the managed email service, with the same templates, three
   languages and retry behaviour as the Local_Implementation.
3. WHERE the object store Switch selects the cloud implementation THE candidate Service
   SHALL store CV files in private storage and hand out only time-limited, per-file
   upload and download links.
4. WHERE the queue Switch selects the cloud implementation THE Services that use a queue
   SHALL put their work on a managed queue and THE Workers SHALL consume it, with a
   bounded number of attempts per message and a place for messages that keep failing.
5. WHERE the model client Switch and the embedding client Switch select the cloud
   implementation THE ai-matching Service SHALL call the managed model service, with the
   same input guard, the same invocation log and the same grounding of the output as the
   Local_Implementation.
6. WHERE a periodic trigger Switch selects the cloud implementation THE reminders, the job
   expiry sweep and the application sweeps SHALL run on a schedule that does not depend on
   any one Service instance being up, and SHALL run once, not once per instance.
7. WHERE the job source Switch and the notes source Switch select their HTTP kinds THE
   ai-matching Service SHALL read jobs and AI-usable notes from the job and candidate
   Services inside the Environment.
8. IF a Cloud_Implementation is selected without the settings it needs THEN THE Service
   SHALL refuse to start and SHALL name the missing setting.
9. IF an object that must be erased cannot be deleted from storage THEN THE candidate
   Service SHALL report the erasure as failed, as it does with the Local_Implementation.
10. THE Local_Implementation of every interface SHALL keep working with no cloud account.

### Requirement 5

**User Story:** As a Platform_Maintainer, I want secrets kept in one managed place and each
Service limited to what it needs, so that a leak or a bug in one Service cannot reach the
rest.

#### Acceptance Criteria

1. THE Environment SHALL hold every Service_Credential in a managed secret store.
2. THE Environment SHALL give each Service only the Service_Credentials it uses.
3. THE Service_Images SHALL contain no Service_Credential.
4. THE logs, the error reports and the deployment output SHALL NOT contain a
   Service_Credential.
5. IF a Service starts in the cloud Environment with a placeholder credential from the
   local examples THEN THE Service SHALL refuse to start.
6. WHEN a Service_Credential is changed in the secret store THEN THE Services that use it
   SHALL pick up the new value on their next start, and the documented procedure SHALL
   say how to rotate a credential that two Services share.
7. THE permissions of each Service SHALL be limited to the resources it uses: its own
   database, its own storage and queues, and its own secrets.

### Requirement 6

**User Story:** As a user of the platform, I want one safe address that serves the site and
the API, so that I never see internal addresses and no one can reach another service's
private routes from the internet.

#### Acceptance Criteria

1. THE Environment SHALL serve the SPA and every public API route at one Public_Origin
   over an encrypted connection.
2. WHEN a request arrives at the Public_Origin for a Service's public route THEN THE
   Environment SHALL deliver it to that Service, so that the SPA needs no other address
   for any Service.
3. IF a request from outside the Environment targets an Internal_Route THEN THE
   Environment SHALL refuse it.
4. THE Services SHALL reach each other only over addresses that are private to the
   Environment.
5. IF a request arrives over an unencrypted connection THEN THE Public_Origin SHALL
   redirect it to the encrypted one.
6. THE SPA SHALL receive no internal address and no cloud resource identifier in any
   file it is served or any response it receives, other than the Public_Origin.
7. THE decision between the possible ways to route public traffic SHALL be recorded with
   its reasons, its cost and what it means for the Internal_Routes.

### Requirement 7

**User Story:** As an HL_Admin who depends on the platform, I want to be told when it is
down or failing, and the Platform_Maintainer to be able to find out why, without
Candidate data leaking into the tools that find out.

#### Acceptance Criteria

1. THE Services SHALL send their logs and metrics to the managed monitoring service,
   kept for a documented period.
2. IF a Service fails its liveness check, or its error rate stays above a documented
   threshold for a documented time THEN THE Environment SHALL alert the named
   recipients.
3. WHEN an unhandled error occurs in a Service or in the SPA THEN THE error tracking
   service SHALL receive it, with the Service, the version and the request route.
4. THE logs, the metrics and the error reports SHALL NOT contain Private_Candidate_Data.
5. IF the public site becomes unreachable THEN THE Environment SHALL alert the named
   recipients within a documented time.
6. WHEN an alert fires THEN THE alert SHALL name the Environment, the Service and a
   link to where to look.
7. THE Environment SHALL expose, for each Service, the commit it is running, so that a
   report can be matched to a version.

### Requirement 8

**User Story:** As a Platform_Maintainer, I want proof that each cloud implementation
behaves like the local one it replaces, so that I do not discover the difference when a
real Candidate does.

#### Acceptance Criteria

1. WHEN the Environment has been provisioned THEN THE Integration_Checks SHALL run the
   contract and end-to-end flows that specs 1 to 11 define against the Cloud_Implementations
   and report each result.
2. THE Integration_Checks SHALL cover, at least: signing in as each of the three roles, a
   CV upload and download through the storage links, a CV parsed in the background and
   confirmed, a score computed in the background and read by a Candidate and by an
   HL_Admin, an email sent and received, and a Service restarted without losing queued
   work.
3. IF a Cloud_Implementation behaves differently from its Local_Implementation THEN THE
   integration check SHALL fail and SHALL name the interface and the difference.
4. THE Integration_Checks SHALL use only invented Candidate data.
5. WHEN the integration checks have finished THEN THE Environment SHALL be left in a state
   in which they can be run again.

## Non-Functional Requirements

### NFR 1: Security and privacy

1. THE Environment SHALL encrypt Private_Candidate_Data at rest.
2. THE Environment SHALL encrypt Private_Candidate_Data in transit.
3. THE Environment SHALL keep Private_Candidate_Data out of every system that is not
   needed to serve it: logs, metrics, error tracking, the pipeline output and backups
   outside the documented retention.
4. THE Platform_Maintainer's access to the Environment SHALL be by named accounts with
   the least access they need, and SHALL be logged.
5. THE Environment SHALL support the erasure of a Candidate end to end: the database
   rows, the stored files and the derived data all go, as the earlier specs require.

### NFR 2: Reliability and recovery

1. THE Environment SHALL recover a failed Service instance without a person acting.
2. THE documented procedure SHALL say how to restore the database from a backup and how
   to roll back a Deployment, and each SHALL have been carried out once and recorded.

### NFR 3: Cost

1. THE design SHALL state the expected monthly cost of an Environment, broken down by
   resource, before anything is provisioned.
2. THE Environment SHALL alert the Platform_Maintainer when its cost passes a documented
   fraction of the agreed budget.
3. THE Environment SHALL be sized for development and integration testing.
4. THE Environment SHALL be possible to stop or destroy when it is not in use.

### NFR 4: Maintainability

1. THE repository SHALL document how to create the Environment, deploy a Service, roll
   back, restore the database, rotate a Service_Credential and destroy the Environment.
2. THE Infrastructure_Code SHALL be checked for formatting and validity on every change,
   as the application code is.

## Open Questions

These need an owner and an answer before design, or at the latest before provisioning:

1. **Account and budget.** Whose cloud account is it (HasoubLabs, or the team's for now),
   who pays, and what is the monthly budget the cost alert (NFR 3.2) is measured against?
2. **Region.** Which region hosts the Environment? It must offer the managed model and
   embedding services in a form that works for Arabic and Hebrew CVs, and the choice may
   matter for where candidate data is stored.
3. **Public routing.** Application load balancer with path routing, or an API gateway
   (open in `docs/tech-stack.md`)? Requirement 6 does not choose; the design must, with
   cost and the effect on Internal_Routes.
4. **Domain and encryption certificate.** Is there a domain name now, or does the first
   Environment use the address the cloud provides?
5. **Email.** Which sender address and domain, and who takes the email service out of its
   test mode so it can send to real addresses?
6. **Models.** Which model versions, and who requests access to them in the account? The
   tech stack names a small model for parsing and a larger one for tips, ranking and
   scoring.
7. **Recovery targets.** Backups are daily (PRD section 15), which fixes the data we can
   lose at up to a day. Is that acceptable, and how long may a restore take?
8. **Alert recipients and thresholds.** Who is told, by what channel, and what error rate
   and downtime are worth waking someone?
9. **Auth in the SPA.** The roadmap says the managed user pool comes with its prebuilt
   sign-in screens. Does this spec include changing the SPA's sign-in to use them (a
   product-visible change), or does that need a spec of its own?
10. **Environments.** One Environment now (the roadmap says development only). When does a
    second one, for production, become necessary, and is a manual approval step needed
    before a production Deployment?
11. **Retention.** How long are logs, backups and error reports kept, given they must not
    hold Private_Candidate_Data and that a Candidate may ask to be erased?

## Out of Scope

- Any change to product behaviour: the same code selects cloud implementations by
  configuration (roadmap, phase 3).
- A production Environment, and production load or penetration testing.
- A custom domain, until Open Question 4 is answered.
- A new microservice, a message broker other than the managed queue, or WebSockets.
- Multi-region or cross-region failover.
- Company accounts, in-platform applications and the other items the PRD lists as not in
  version 1.
- Running costs and operations after hand-over, beyond the documentation NFR 4 asks for.

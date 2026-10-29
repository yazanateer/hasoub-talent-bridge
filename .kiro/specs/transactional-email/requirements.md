# Requirements Document

**Status:** approved (2026-10-25)

## Introduction

This feature establishes a reusable transactional-email capability for Hasoub
Talent Bridge. Several product workflows already in the platform need to send an
email to a specific person as the direct result of something that just happened:
`identity-service` must deliver an email-verification message and a
password-reset message (owned by `auth-and-roles`, spec 1), and
`candidate-service` must deliver a candidate decline notification (owned by
`candidate-registration-and-review`, spec 2). Those owning specs deliberately
deferred the email-delivery mechanics to this spec; they only established that
the messages are issued and what each message must enable. This feature supplies
those mechanics.

This capability is **shared technical infrastructure, not a new microservice**.
Per the roadmap, the notification infrastructure is not a sixth service; the
service that owns each notification workflow keeps its business workflow and
consumes the email capability through a narrow Email_Sender_Interface selected by
configuration. The reusable technical code (the interface contract and its local
implementations) lives where cross-cutting technical code is allowed
(`backend/shared/`); it carries no product, business or domain logic. Deciding
when and why to notify, what a message means, and the durability of the
originating transaction stays in the originating Owning_Service.

Per the roadmap's local-first delivery strategy, the Email_Sender_Interface is
backed by a Local_Email_Sink for development (a console / local SMTP sink that
works with no AWS account) and has a documented slot for Amazon SES as the
deferred cloud implementation, wired in later by `infra-baseline` (spec 12).
Switching between the local and cloud implementations is a configuration change,
never a business-logic code change. This spec provisions no AWS resource and
contacts no AWS endpoint in development or tests.

Every user-facing string in an email is produced from Templates available in
English, Arabic and Hebrew, selected by the recipient's preferred language with
a defined fallback, and rendered correctly for right-to-left scripts; no
user-facing display string is hardcoded. Privacy invariants are preserved:
candidate-facing email never carries admin notes, one-on-one write-ups, internal
assessment or internal rationale. Tokens and links embedded in email honor the
single-use, time-limited semantics defined by the issuing service and are never
logged in plaintext outside the dev-only reveal path.

### Scope boundaries

In scope:

- A reusable Transactional_Email sending capability triggered by existing
  product workflows, consumed by each Owning_Service through the
  Email_Sender_Interface selected by configuration.
- The Email_Sender_Interface abstraction: a Local_Email_Sink implementation for
  development that needs no AWS account, and a documented, configuration-selected
  slot for the SES cloud implementation deferred to `infra-baseline`.
- Delivery of the email-verification and password-reset notifications required by
  `auth-and-roles`, embedding the action that the issued Verification_Token /
  Reset_Token enables and honoring the non-disclosure rule for password-reset
  requests.
- Delivery of the candidate decline notification consuming
  `candidate-service`'s existing `notify_decline` seam, carrying only the
  Candidate-visible Decline_Message.
- Observable Delivery_States and failure behavior, including bounded retries,
  terminal failure after retry exhaustion, and the guarantee that an email-path
  failure never rolls back the originating service's committed transaction.
- Idempotent handling of duplicate trigger events through an Idempotency_Key and
  a dedup window.
- Templates with EN/AR/HE content, locale selection with fallback, RTL-correct
  rendering, and safe embedding of links and tokens.
- Resolving a recipient's deliverable email address and Recipient_Locale through
  each service's published contract via a typed client, with no cross-service
  database access.
- Local-development and testing behavior that runs entirely without AWS, with the
  Local_Email_Sink recording outbound messages for verification.
- Observability and audit of each send attempt and its outcome, correlated to the
  triggering event, against a local logging sink in phase 2.

Out of scope (explicitly deferred or owned elsewhere):

- **No sixth microservice is created.** The five-service architecture
  (identity, candidate, job, application, ai-matching) is preserved; this feature
  adds shared technical code and per-service integration only.
- **No business-workflow ownership moves into shared code.** The shared
  email code holds no product, business or domain logic; each Owning_Service
  retains the decision of when and why to notify and the durability of its
  originating transaction.
- **AWS infrastructure is deferred** to `infra-baseline` (spec 12). This spec
  does NOT provision, require, configure or contact SES, SQS, Terraform, ECS,
  S3, CloudWatch, Sentry or any AWS resource. SES is named only as the future
  cloud implementation of the Email_Sender_Interface, and the CloudWatch /
  Sentry destinations for logs are wired later by `infra-baseline`.
- **Marketing, bulk and promotional email** are out of scope; only transactional
  messages triggered by a specific product event are covered.
- **The digest / batching primitive and per-user notification-frequency
  settings** named in the roadmap are consumed by later notification features
  (for example `threads`, spec 9, and `one-on-one-scheduling`, spec 5); this
  spec establishes the single-message transactional send path those features
  build on and does not itself specify the 30-minute digest behavior.
- **The business meaning, issuance rules and token lifetimes** of the
  Verification_Token, Reset_Token and Decline_Message remain owned by
  `auth-and-roles` (spec 1) and `candidate-registration-and-review` (spec 2);
  this spec consumes them and delivers them.
- **Candidate, job, application and AI functionality** unrelated to email
  delivery is not specified here.

## Glossary

- **Platform**: The Hasoub Talent Bridge system as a whole.
- **Transactional_Email**: A single email message issued to one recipient as the
  direct result of a specific product event (for example email verification,
  password reset, candidate decline); never a marketing or bulk message.
- **Owning_Service**: The existing backend service that owns a notification
  workflow and triggers a Transactional_Email through the
  Email_Sender_Interface. In this spec the Owning_Services are
  `identity-service` (verification and password-reset messages) and
  `candidate-service` (the decline notification).
- **Email_Capability**: The reusable transactional-email sending capability
  defined by this feature, comprising the Email_Sender_Interface, its
  implementations, the Template rendering, Delivery_State tracking and
  idempotency handling.
- **Email_Sender_Interface**: The narrow, configuration-selected interface
  through which an Owning_Service hands a prepared message to the
  Email_Capability for delivery, independent of whether the local or cloud sender
  is active.
- **Email_Sender_Implementation**: A concrete backing of the
  Email_Sender_Interface. The Local_Email_Sink is the development implementation;
  the SES sender is the deferred cloud implementation.
- **Local_Email_Sink**: The development Email_Sender_Implementation that captures
  and records outbound messages (console / local SMTP sink) without contacting
  any AWS endpoint and without sending real email.
- **SES_Sender**: The deferred cloud Email_Sender_Implementation backed by Amazon
  SES, wired in by `infra-baseline` (spec 12); named here only as a configuration
  slot and not built or contacted in this spec.
- **Template**: A named, localized message definition that, combined with typed
  template data, produces the subject and body of a Transactional_Email.
- **Recipient_Locale**: The recipient's preferred language, one of `en`, `ar` or
  `he`, used to select the Template language.
- **Default_Locale**: The fallback language used when a Recipient_Locale is
  absent or unsupported; the Default_Locale is `en`.
- **Rendered_Message**: The concrete subject and body produced by applying typed
  template data to a Template in a selected language, including any embedded
  link or token.
- **Delivery_State**: The observable state of a Transactional_Email send,
  one of `Queued`, `Accepted`, `Sent`, or `Failed`.
- **Idempotency_Key**: A value supplied with a trigger event that uniquely
  identifies the logical message, used to deduplicate repeated or retried
  trigger events within the Dedup_Window.
- **Dedup_Window**: The configured time span during which a second trigger event
  bearing an already-seen Idempotency_Key is treated as a duplicate and does not
  produce an additional recipient-visible email.
- **Send_Attempt**: A single invocation of the active Email_Sender_Implementation
  for one Transactional_Email.
- **Max_Attempts**: The configured bound on Send_Attempts for one
  Transactional_Email, after which a transient failure becomes terminal.
- **Verification_Token**: The single-use, time-limited token issued by
  `identity-service` that confirms ownership of an email address.
- **Reset_Token**: The single-use, time-limited token issued by
  `identity-service` that authorizes setting a new password.
- **Decline_Message**: The Candidate-visible message provided by an HL_Admin when
  a candidate is declined, owned by `candidate-service`.
- **Internal_Content**: Any admin-internal content — admin notes, one-on-one
  write-ups, internal assessment or internal rationale — that a candidate never
  receives.
- **Delivery_Record**: The observability and audit record of a Send_Attempt and
  its outcome, correlated to the triggering event, carrying a timestamp and,
  where applicable, the acting actor.
- **Identity_Service**: The `identity-service` backend application; an
  Owning_Service and the source of truth for accounts and their email address and
  Recipient_Locale.
- **Candidate_Service**: The `candidate-service` backend application; an
  Owning_Service that issues the decline notification addressed by account
  identifier.

## Requirements

### Requirement 1: Reusable transactional-email sending capability

**User Story:** As an engineer on an Owning_Service, I want a reusable way to send a transactional email triggered by a product event, so that each workflow can notify a recipient without each service re-implementing email delivery.

#### Acceptance Criteria

1. WHEN an Owning_Service submits a send request through the Email_Sender_Interface with a recipient email address, a Template identifier, typed template data, a Recipient_Locale and an Idempotency_Key, THE Email_Capability SHALL produce a Rendered_Message and hand it to the active Email_Sender_Implementation for delivery.
2. THE Email_Capability SHALL expose exactly one send operation signature through the Email_Sender_Interface, such that every Owning_Service triggers a Transactional_Email through that same interface.
3. IF a send request omits the recipient email address, the Template identifier or the Idempotency_Key, THEN THE Email_Capability SHALL reject the request with a validation error identifying each missing field and SHALL NOT perform a Send_Attempt.
4. IF a send request names a Template identifier that is not defined, THEN THE Email_Capability SHALL reject the request with an error identifying the unknown Template and SHALL NOT perform a Send_Attempt.
5. THE Email_Capability SHALL only send Transactional_Email messages triggered by a product event and SHALL NOT provide any bulk, marketing or promotional sending operation.
6. THE Email_Capability SHALL contain no product, business or domain logic, such that the decision of when and why to send and the meaning of each message remain with the Owning_Service.

### Requirement 2: Configurable email-sender interface with local and cloud implementations

**User Story:** As an engineer, I want email delivery to run against a local sink in development and remain swappable for SES later, so that the team builds and tests locally now and deploys to AWS later without rewriting business logic.

#### Acceptance Criteria

1. THE Email_Capability SHALL perform every Send_Attempt exclusively through the Email_Sender_Interface and SHALL contain no direct call to any specific email-provider SDK or endpoint in any Owning_Service's API or service layers.
2. WHERE the active Email_Sender_Implementation is selected by a single configuration value resolved at startup, THE Owning_Service SHALL instantiate exactly one Email_Sender_Implementation for the process lifetime.
3. WHERE the configuration value selects the Local_Email_Sink, THE Email_Capability SHALL render and record every outbound message entirely in-process or against a local sink without opening any network connection to an AWS endpoint and without sending real email.
4. IF the configuration value selecting the active Email_Sender_Implementation is absent or does not match a known implementation, THEN THE Owning_Service SHALL fail to start and SHALL emit a startup error identifying the missing or invalid configuration value, leaving no Email_Sender_Interface operation reachable.
5. WHEN the configured Email_Sender_Implementation value is changed to another known implementation and the service is restarted, THE Email_Capability SHALL route every Send_Attempt to the newly configured implementation while every Owning_Service business-logic code path, Template and interface contract remains unchanged.
6. THE Email_Capability SHALL NOT require, provision, create or open a connection to any AWS resource to satisfy any requirement in this spec, and SHALL expose no configuration key whose absence blocks local development.
7. THE Email_Capability SHALL obtain every Email_Sender_Implementation credential and setting from environment variables, each documented with a non-secret placeholder in the owning service's `.env.example`, with no secret value committed to the repository.
8. THE Email_Capability SHALL reserve a documented SES_Sender slot behind the Email_Sender_Interface, such that enabling the cloud implementation during `infra-baseline` is a configuration change and requires no change to any Owning_Service business logic or Template.

### Requirement 3: Email-verification notification

**User Story:** As a newly registered user, I want to receive an email that lets me verify my address, so that I can activate my account.

#### Acceptance Criteria

1. WHEN Identity_Service issues a send-verification event carrying the recipient email address and a Verification_Token, THE Email_Capability SHALL produce a Rendered_Message that embeds the verification action the Verification_Token enables and SHALL submit it for delivery through the Email_Sender_Interface.
2. THE Email_Capability SHALL embed the Verification_Token in the Rendered_Message such that the single-use, time-limited semantics defined by Identity_Service are preserved and the Email_Capability does not alter, extend or re-issue the Verification_Token.
3. THE Email_Capability SHALL NOT persist the plaintext Verification_Token beyond what one delivery of the message requires, and SHALL NOT retain the plaintext Verification_Token after the Transactional_Email reaches a terminal Delivery_State of `Sent` or `Failed`.
4. WHEN a resend-verification event is issued for the same recipient with a newly issued Verification_Token, THE Email_Capability SHALL treat it as a distinct Transactional_Email bearing a distinct Idempotency_Key and SHALL deliver the newly issued Verification_Token.
5. THE Email_Capability SHALL select the verification Template language by the recipient's Recipient_Locale and SHALL apply the Default_Locale fallback defined in Requirement 7.

### Requirement 4: Password-reset notification

**User Story:** As a user who requested a password reset, I want to receive an email that lets me set a new password, so that I can regain access to my account.

#### Acceptance Criteria

1. WHEN Identity_Service issues a send-password-reset event carrying the recipient email address and a Reset_Token, THE Email_Capability SHALL produce a Rendered_Message that embeds the password-reset action the Reset_Token enables and SHALL submit it for delivery through the Email_Sender_Interface.
2. THE Email_Capability SHALL embed the Reset_Token in the Rendered_Message such that the single-use, time-limited semantics defined by Identity_Service are preserved and the Email_Capability does not alter, extend or re-issue the Reset_Token.
3. THE Email_Capability SHALL NOT persist the plaintext Reset_Token beyond what one delivery of the message requires, and SHALL NOT retain the plaintext Reset_Token after the Transactional_Email reaches a terminal Delivery_State of `Sent` or `Failed`.
4. THE Email_Capability SHALL send a password-reset email only in response to a send-password-reset event issued by Identity_Service and SHALL NOT itself determine whether the recipient email address belongs to a registered account, so that the non-disclosing behavior defined by Identity_Service is not undermined.
5. THE Email_Capability SHALL select the password-reset Template language by the recipient's Recipient_Locale and SHALL apply the Default_Locale fallback defined in Requirement 7.

### Requirement 5: Candidate decline notification

**User Story:** As a declined candidate, I want to receive an email with the message HasoubLabs chose to share, so that I understand the outcome without seeing any internal reasoning.

#### Acceptance Criteria

1. WHEN Candidate_Service issues a notify-decline event carrying the recipient account identifier and the Candidate-visible Decline_Message, THE Email_Capability SHALL produce a Rendered_Message that carries the Decline_Message and SHALL submit it for delivery through the Email_Sender_Interface.
2. THE Email_Capability SHALL include only the supplied Decline_Message as the decline content of the Rendered_Message and SHALL NOT include any Internal_Content in any part of the message.
3. IF a notify-decline event supplies content beyond the Candidate-visible Decline_Message, THEN THE Email_Capability SHALL deliver only the Decline_Message and SHALL exclude every other supplied field from the Rendered_Message.
4. WHEN a notify-decline event is processed, THE Email_Capability SHALL resolve the recipient's deliverable email address and Recipient_Locale through the mechanism defined in Requirement 8.
5. THE Email_Capability SHALL select the decline Template language by the resolved Recipient_Locale and SHALL apply the Default_Locale fallback defined in Requirement 7.

### Requirement 6: Delivery states and durability of the originating transaction

**User Story:** As HasoubLabs, I want each email's delivery outcome to be observable and I want a failed email to never undo the product action that triggered it, so that committed business state stays correct regardless of email delivery.

#### Acceptance Criteria

1. THE Email_Capability SHALL represent each Transactional_Email's Delivery_State as exactly one of `Queued`, `Accepted`, `Sent` or `Failed`.
2. WHEN a send request is accepted for processing, THE Email_Capability SHALL set the Transactional_Email's Delivery_State to `Queued`.
3. WHEN the active Email_Sender_Implementation accepts a Transactional_Email for delivery, THE Email_Capability SHALL set its Delivery_State to `Accepted` and, upon confirmed handoff for delivery, to `Sent`.
4. WHEN a Send_Attempt fails transiently and the number of Send_Attempts has not reached Max_Attempts, THE Email_Capability SHALL retain a non-terminal Delivery_State and SHALL schedule a further Send_Attempt.
5. WHEN Send_Attempts reach Max_Attempts without a confirmed handoff for delivery, THE Email_Capability SHALL set the Transactional_Email's Delivery_State to the terminal state `Failed` and SHALL record the terminal failure.
6. IF any Send_Attempt, rendering step or Delivery_State transition fails, THEN THE failure SHALL NOT roll back, alter or undo the originating Owning_Service's already-committed business transaction.
7. WHEN a Transactional_Email reaches a terminal Delivery_State of `Sent` or `Failed`, THE Email_Capability SHALL treat that Delivery_State as final and SHALL perform no further Send_Attempt for that Transactional_Email except through a new trigger event bearing a distinct Idempotency_Key.

### Requirement 7: Localized templates with fallback and RTL correctness

**User Story:** As a recipient, I want the email in my preferred language and correctly laid out for my script, so that I can read and act on it.

#### Acceptance Criteria

1. THE Email_Capability SHALL provide each Template with content in English (`en`), Arabic (`ar`) and Hebrew (`he`).
2. WHEN a Rendered_Message is produced, THE Email_Capability SHALL select the Template language matching the recipient's Recipient_Locale WHERE the Recipient_Locale is one of `en`, `ar` or `he`.
3. IF the recipient's Recipient_Locale is absent or is not one of `en`, `ar` or `he`, THEN THE Email_Capability SHALL render the Template in the Default_Locale `en`.
4. THE Email_Capability SHALL produce every user-facing string in a Rendered_Message from a Template and typed template data, such that no user-facing display string is hardcoded in business logic.
5. WHERE the selected Template language is a right-to-left script, THE Email_Capability SHALL render the Rendered_Message with right-to-left layout direction.
6. THE Email_Capability SHALL embed every link and token into the Rendered_Message so that the embedded value is preserved exactly and is safe to include in the message body.

### Requirement 8: Recipient address and locale resolution without cross-service database access

**User Story:** As an engineer, I want an Owning_Service that triggers an email by account identifier to obtain the recipient's email address and preferred language without reaching into another service's database, so that service boundaries stay intact.

#### Acceptance Criteria

1. WHEN an Owning_Service triggers a Transactional_Email addressed by an account identifier rather than by email address, THE Owning_Service SHALL resolve the recipient's deliverable email address and Recipient_Locale through Identity_Service's published contract via a typed client in that service's `app/clients/`.
2. THE Owning_Service SHALL NOT read or write Identity_Service's database or schema directly to obtain the recipient's email address or Recipient_Locale.
3. IF the recipient's email address cannot be resolved for a triggered Transactional_Email, THEN THE Email_Capability SHALL NOT perform a Send_Attempt, SHALL record the unresolved recipient as a terminal `Failed` Delivery_State, and the failure SHALL NOT roll back the originating Owning_Service's committed business transaction.
4. IF the recipient's Recipient_Locale cannot be resolved, THEN THE Email_Capability SHALL render the Transactional_Email in the Default_Locale `en`.
5. THE Owning_Service SHALL obtain the address of Identity_Service's contract from configuration and SHALL NOT include or expose any internal service address in any response returned to the Frontend.

### Requirement 9: Idempotency and bounded retries

**User Story:** As a recipient, I want a repeated or retried trigger to not flood me with duplicate emails, so that I receive each transactional message once.

#### Acceptance Criteria

1. WHEN two or more trigger events bearing the same Idempotency_Key are received within the Dedup_Window, THE Email_Capability SHALL deliver at most one recipient-visible Transactional_Email for that Idempotency_Key.
2. WHEN a trigger event bearing an Idempotency_Key already seen within the Dedup_Window is received, THE Email_Capability SHALL treat the event as a duplicate and SHALL NOT perform an additional Send_Attempt that produces a second recipient-visible email.
3. THE Email_Capability SHALL resolve the Dedup_Window and Max_Attempts from configuration, each with a defined default value.
4. WHEN a Send_Attempt fails transiently, THE Email_Capability SHALL retry delivery up to Max_Attempts total Send_Attempts without producing more than one recipient-visible email for the Transactional_Email.
5. WHILE retrying a transient failure, THE Email_Capability SHALL preserve the Transactional_Email's Idempotency_Key, such that retries never multiply recipient-visible emails.
6. WHEN distinct trigger events bear distinct Idempotency_Keys, THE Email_Capability SHALL treat each as a separate Transactional_Email and SHALL deliver each independently.

### Requirement 10: Ownership boundary between shared code and owning services

**User Story:** As an architect, I want the email capability to send what it is asked to send and nothing more, so that business-workflow ownership stays in the originating service and no sixth microservice appears.

#### Acceptance Criteria

1. THE Email_Capability SHALL reside in shared technical code or be consumed by the Owning_Service and SHALL NOT be deployed as a separate sixth microservice, preserving the five-service architecture.
2. THE shared Email_Capability code SHALL contain no product, business or domain logic and SHALL NOT own any Owning_Service's workflow state or decide any product state.
3. THE Email_Capability SHALL send only the message content and recipient supplied by the triggering Owning_Service and SHALL NOT determine when or why a Transactional_Email is triggered.
4. THE Email_Capability SHALL NOT read or write any Owning_Service's database or schema directly.
5. WHEN an Owning_Service's committed business transaction has completed before a Transactional_Email is triggered, THE Email_Capability SHALL treat that transaction's durability as owned by the Owning_Service and SHALL NOT make the committed state conditional on delivery success.

### Requirement 11: Local development and testing without AWS

**User Story:** As an engineer, I want to run and test every email flow locally without an AWS account, so that the candidate journey is demonstrable end to end on the local stack.

#### Acceptance Criteria

1. WHERE the Local_Email_Sink is the active Email_Sender_Implementation, THE Email_Capability SHALL capture and record each outbound Rendered_Message so that it is inspectable locally without sending real email.
2. WHEN the automated test suite for the Email_Capability runs with no AWS credentials or AWS environment configuration present, THE tests SHALL exercise the Email_Sender_Interface against the Local_Email_Sink and SHALL complete with a pass result.
3. THE automated tests SHALL NOT contact any AWS endpoint and SHALL NOT send real email.
4. WHEN a verification, password-reset or decline flow is exercised end to end against the Local_Email_Sink, THE Local_Email_Sink SHALL record the resulting Rendered_Message and its Delivery_State so the flow is verifiable.
5. THE Email_Capability SHALL expose the same Email_Sender_Interface contract to tests and to runtime, such that a test exercising the Local_Email_Sink validates the same contract the SES_Sender will later satisfy.

### Requirement 12: Privacy, secret handling and observability of delivery

**User Story:** As HasoubLabs, I want each send recorded for audit without leaking secrets or internal content, so that delivery is observable and privacy and security invariants hold.

#### Acceptance Criteria

1. WHEN a Send_Attempt completes, THE Email_Capability SHALL record a Delivery_Record capturing the outcome of the Send_Attempt, the resulting Delivery_State, a correlation reference to the triggering event, and a timestamp, and WHERE an acting actor is associated with the trigger, the acting actor identifier.
2. THE Email_Capability SHALL NOT write any plaintext Verification_Token or Reset_Token to a Delivery_Record or to any log outside the dev-only token-reveal path.
3. WHILE the active Email_Sender_Implementation is not the Local_Email_Sink, THE Email_Capability SHALL NOT log the sensitive body content of a Rendered_Message.
4. THE Email_Capability SHALL exclude every Internal_Content value from every Delivery_Record and from every log entry for a candidate-facing Transactional_Email.
5. THE Email_Capability SHALL minimize recipient personal data retained in a Delivery_Record to what delivery and audit require.
6. THE Email_Capability SHALL emit its Delivery_Records and logs to the Platform's local logging sink in phase 2, such that the CloudWatch and Sentry destinations are wired later by `infra-baseline` without a change to the Email_Capability's logging calls.

## Out of Scope

- Creating a sixth microservice or moving any product, business or domain logic
  into shared code; the five-service architecture is preserved and workflow
  ownership stays in each Owning_Service.
- Provisioning, configuring or contacting SES, SQS, Terraform, ECS, S3,
  CloudWatch, Sentry or any AWS resource; SES is named only as the deferred
  cloud implementation wired in by `infra-baseline` (spec 12).
- Marketing, bulk or promotional email.
- The digest / batching primitive (immediate first message, then 30-minute
  digest) and per-user notification-frequency settings, consumed by later
  notification specs such as `one-on-one-scheduling` (spec 5) and `threads`
  (spec 9).
- The business meaning, issuance rules and token lifetimes of the
  Verification_Token, Reset_Token and Decline_Message, owned by `auth-and-roles`
  (spec 1) and `candidate-registration-and-review` (spec 2).
- Candidate, job, application and AI functionality unrelated to transactional
  email delivery.

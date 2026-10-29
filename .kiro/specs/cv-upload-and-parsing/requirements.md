# Requirements Document

**Status:** approved (2026-10-25)

## Introduction

This feature adds candidate CV upload, parsing and confirmation to Hasoub
Talent Bridge. After a Candidate has a Candidate_Record (created by
`candidate-registration-and-review`, spec 2), the Candidate uploads a CV
document, the Platform extracts text and produces a structured AI extraction of
the CV with field-level confidence and provenance, and the Candidate reviews,
corrects and explicitly confirms the extracted facts. Only confirmed CV-derived
facts become canonical candidate facts and only then become eligible for later
search and matching. No parsed value is ever treated as canonical, and no CV
data ever enters search or matching, until the Candidate confirms it.

This is a multi-service feature with a strict ownership split. `candidate-service`
is the source of truth for CV metadata — the CV_Document record, its CV_Versions,
the reference to each Original_File in object storage, upload metadata, the
observable Parse_Status, which version is current, the confirmation state, and
the Confirmed_CV_Facts persisted as canonical candidate data. `ai-matching-service`
owns the parsing and extraction work and the AI-derived parsing artifacts: the
Raw_Extraction (extracted text, including OCR_Fallback output) and the
Structured_Extraction (Extracted_Fields each carrying Field_Confidence and
Field_Provenance). `ai-matching-service` MUST NOT independently promote any
parsing artifact to canonical candidate data; promotion happens only through
`candidate-service` after Candidate confirmation. This feature INTRODUCES the
first domain models in `ai-matching-service`.

The two services communicate only through approved service contracts: a typed
REST client living in the calling service's `app/clients/` consuming the target
service's published contract, and an approved asynchronous background workflow
through the Background_Queue_Interface where a worker is required. Neither
service reads or writes the other's database or schema, and no cross-service
foreign key exists; `candidate-service` links records to an Account solely by
Account_Identifier, as established in spec 2. The background worker that runs
parsing belongs to `ai-matching-service`, the service that owns the parsing
workflow; this feature creates no sixth microservice.

Three infrastructure concerns are accessed through narrow,
configuration-selected interfaces, each with a local implementation for
development and a cloud implementation wired in later by configuration, so that
local development needs no AWS account. The Object_Storage_Interface stores and
serves the Original_File (local storage with presigned-style URLs for dev; S3
presigned URLs as the future cloud implementation). The Background_Queue_Interface
carries parse work to the worker (a local in-process or container queue for dev;
SQS plus worker tasks as the future cloud implementation). The Model_Client_Interface
provides structured AI extraction (a local stub or recorded fixtures for dev;
Bedrock Claude with structured output as the future cloud implementation).
Selecting between a local and a cloud implementation is a configuration change,
not a change to business logic, and this feature provisions no AWS resource;
object storage, the queue, and model access are defined only as observable,
configurable behavior. The architecture established here remains compatible with
the later S3, SQS and AWS integration owned by `infra-baseline` (spec 12) without
provisioning any of it now.

Privacy and access control are enforced server-side in every case, never only
in the Frontend. A Candidate may upload, read and act on only the CV data linked
to the Candidate's own Candidate_Record; an HL_Admin's access follows the
platform's role rules; role-restricted response shapes are separate schemas, not
one schema with fields blanked out. Every relevant state change — upload, each
Parse_Status transition, confirmation, and each new CV_Version — is recorded on
the Candidate_Timeline with the acting actor and a timestamp. The AI never
invents a skill, employer, date, number or qualification: every Extracted_Field
is traceable to source text through its Field_Provenance.

### Scope boundaries

In scope:

- Candidate upload of a CV document associated with the Candidate's own
  Candidate_Record, with server-side own-record-only enforcement, through the
  Object_Storage_Interface.
- File-type and file-size validation for the CV upload, with a configurable
  maximum size bound and a defined set of accepted document types, rejecting
  unsupported or oversized files with a clear, testable validation error and
  persisting nothing canonical for a rejected upload.
- CV metadata ownership in `candidate-service`: the CV_Document record, its
  CV_Versions, the Original_File reference, upload metadata, the observable
  Parse_Status, the current-version marker, the confirmation state, and the
  Confirmed_CV_Facts.
- Parsing and extraction owned by `ai-matching-service`: text extraction from
  supported documents, OCR_Fallback for scanned or image-only documents whose
  direct text extraction yields insufficient text, multilingual handling for
  English, Arabic and Hebrew, and Structured_Extraction whose Extracted_Fields
  each carry Field_Confidence and Field_Provenance, with no fabricated facts.
- The cross-service parsing contract: `candidate-service` requests a Parse_Job
  from `ai-matching-service` through the approved contract; the work runs
  asynchronously via the Background_Queue_Interface; the Parse_Status is
  reported back and observable; failure, timeout and retry-safe behavior are
  defined as observable behavior without pinning concrete endpoints.
- The observable Parse_Status lifecycle (Uploaded → Parsing → Parsed →
  Confirmed, with a Failed state), retry-safe and idempotent processing, and no
  partial or duplicate promotion on retries.
- Candidate review and correction of the Structured_Extraction, display of
  Field_Confidence and Field_Provenance where required, correction of values
  before confirmation, and explicit confirmation, after which only confirmed
  facts are persisted through `candidate-service` as Confirmed_CV_Facts.
- Handling of parsing failures, unsupported or corrupt files, and timeouts,
  preserving the Original_File and its upload metadata even when parsing fails.
- CV versioning and re-upload: tracking CV_Versions, marking the current
  version, defining the effect on prior Confirmed_CV_Facts, requiring
  confirmation again for a new version, and preserving each version's
  Original_File.
- Server-side privacy and access control for CV data, with own-record-only
  access for Candidates and role-restricted response shapes.
- Local development and testing without AWS, through the local implementations
  of the three configured interfaces, with the architecture kept compatible
  with later S3, SQS and AWS integration.
- Frontend upload, parse-status, review-and-correction and confirmation
  behavior, with all user-facing strings provided through i18n keys in English,
  Arabic and Hebrew and correct rendering in RTL.

Out of scope (explicitly deferred or owned elsewhere):

- **Authentication, accounts and roles** are owned by `auth-and-roles`
  (spec 1). This feature treats the identity account/Role/Session model as an
  established upstream contract.
- **Candidate registration, the lifecycle state machine and the candidate
  review process** are owned by `candidate-registration-and-review` (spec 2).
  This feature adds CV data to an existing Candidate_Record and appends to the
  existing Candidate_Timeline; it does not change the lifecycle state machine or
  the review process.
- **Job matching, suitability scoring, embeddings, semantic search, CV guidance
  and AI-assisted candidate search** are owned by `matching-and-scoring`
  (spec 10). This feature only makes Confirmed_CV_Facts eligible for that later
  work; it computes no score, embedding, or match.
- **The full candidate file view, two-tier admin notes and the view audit log**
  are owned by `candidate-file-and-admin-notes` (spec 6).
- **Transactional email delivery mechanics** are owned by `transactional-email`
  (spec 3).
- **Applications, jobs, threads, one-on-one scheduling and the admin
  dashboard** are owned by their respective specs and take no part here.
- **AWS infrastructure and the cloud implementations of the
  Object_Storage_Interface, Background_Queue_Interface and Model_Client_Interface**
  are owned by `infra-baseline` (spec 12). This feature provisions no AWS
  resource and expresses only observable, configurable behavior.

## Glossary

- **Platform**: The Hasoub Talent Bridge system as a whole.
- **Candidate_Service**: The `candidate-service` backend application; the source
  of truth for the Candidate_Record, the Candidate_Timeline, CV metadata (the
  CV_Document, CV_Versions, the Original_File reference, upload metadata,
  Parse_Status, the current-version marker and the confirmation state) and the
  Confirmed_CV_Facts.
- **AI_Matching_Service**: The `ai-matching-service` backend application; the
  owner of the parsing and extraction workflow and of the AI-derived parsing
  artifacts (the Raw_Extraction and the Structured_Extraction). It does not
  promote any parsing artifact to canonical candidate data.
- **Frontend**: The React single-page application that talks to the Platform
  through a single public API origin.
- **Role**: One of exactly three values defined by identity-service: `HL_Admin`,
  `Candidate`, `Referrer`.
- **HL_Admin**: A Hasoub staff account with administrative privileges.
- **Candidate**: A community-member account seeking a tech job.
- **Account_Identifier**: The stable identifier issued by identity-service for
  an Account, used by Candidate_Service to link records to an Account; a plain
  string with no cross-service foreign key.
- **Session**: An authenticated context established by identity-service, carrying
  the Account_Identifier and the Role of the acting Account.
- **Candidate_Record**: The Candidate_Service record linked one-to-one to a
  Candidate Account by Account_Identifier, as defined in spec 2.
- **Candidate_Timeline**: The append-only record of Candidate_Record events, each
  entry carrying the acting actor identifier and a timestamp, introduced in
  spec 2.
- **CV_Document**: The Candidate_Service record representing a Candidate's CV for
  one Candidate_Record, grouping one or more CV_Versions and naming the current
  CV_Version.
- **CV_Version**: One uploaded iteration of a CV_Document, holding its own
  Original_File reference, upload metadata, Parse_Status, confirmation state and,
  once confirmed, its Confirmed_CV_Facts.
- **Original_File**: The exact file bytes a Candidate uploaded for a CV_Version,
  stored through the Object_Storage_Interface and preserved unchanged.
- **Accepted_File_Type**: A document type the Platform accepts for CV upload, from
  a defined set (PDF and DOCX documents).
- **Maximum_File_Size**: The configurable upper bound on the size of an uploaded
  CV file.
- **Object_Storage_Interface**: The narrow, configuration-selected interface
  through which the Platform stores and serves an Original_File (a local
  implementation with presigned-style URLs for development; S3 presigned URLs as
  the future cloud implementation).
- **Background_Queue_Interface**: The narrow, configuration-selected interface
  through which a Parse_Job is dispatched to the AI_Matching_Service worker (a
  local in-process or container queue for development; SQS plus worker tasks as
  the future cloud implementation).
- **Model_Client_Interface**: The narrow, configuration-selected interface
  through which AI_Matching_Service obtains a Structured_Extraction (a local stub
  or recorded fixtures for development; Bedrock Claude with structured output as
  the future cloud implementation).
- **Parse_Job**: A unit of parsing work for one CV_Version, owned and processed
  by AI_Matching_Service, with an idempotency key that makes repeated processing
  of the same CV_Version safe.
- **Parse_Status**: The observable processing state of a CV_Version, one of
  `Uploaded`, `Parsing`, `Parsed`, `Confirmed`, `Failed`.
- **Raw_Extraction**: The extracted text of a CV_Version produced by
  AI_Matching_Service, including any OCR_Fallback output; a parsing artifact,
  never canonical candidate data.
- **OCR_Fallback**: Optical-character-recognition extraction applied by
  AI_Matching_Service when direct text extraction of a CV_Version yields
  insufficient text.
- **Structured_Extraction**: The structured result produced by AI_Matching_Service
  from the Raw_Extraction, composed of Extracted_Fields; a parsing artifact, never
  canonical candidate data until confirmed.
- **Extracted_Field**: One field of a Structured_Extraction carrying a value, a
  Field_Confidence and a Field_Provenance.
- **Field_Confidence**: A confidence indicator attached to an Extracted_Field
  expressing how certain the extraction is of that field's value.
- **Field_Provenance**: A reference from an Extracted_Field to the source text in
  the Raw_Extraction from which the field's value was derived.
- **Confirmed_CV_Facts**: The structured CV-derived facts a Candidate has
  explicitly confirmed for a CV_Version, persisted by Candidate_Service as
  canonical candidate data and the only CV-derived data eligible for later search
  and matching.

## Requirements

### Requirement 1: Candidate uploads a CV to their own record

**User Story:** As a Candidate, I want to upload my CV to my own candidate record, so that HasoubLabs can review my background.

#### Acceptance Criteria

1. WHEN a CV upload is received through a Session whose Role is `Candidate` and whose Account_Identifier is linked to the target Candidate_Record, and the uploaded file satisfies the type and size rules in Requirement 2, THE Candidate_Service SHALL store the Original_File through the Object_Storage_Interface and create a CV_Version whose Parse_Status is `Uploaded`.
2. WHEN a CV upload creates the first CV_Version for a Candidate_Record that has no existing CV_Document, THE Candidate_Service SHALL create the CV_Document and set the new CV_Version as the current CV_Version.
3. IF a CV upload is received through a Session whose Account_Identifier is not linked to the target Candidate_Record, THEN THE Candidate_Service SHALL reject the upload with a forbidden result and SHALL NOT store any Original_File and SHALL NOT create a CV_Version.
4. IF a CV upload is received through a Session whose Role is not `Candidate`, THEN THE Candidate_Service SHALL reject the upload with a forbidden result and SHALL NOT store any Original_File and SHALL NOT create a CV_Version.
5. IF a CV upload presents no authenticated Session, THEN THE Candidate_Service SHALL reject the upload with an unauthenticated result and SHALL NOT store any Original_File and SHALL NOT create a CV_Version.
6. WHEN a CV_Version is created by an upload, THE Candidate_Service SHALL store upload metadata for that CV_Version comprising the original file name, the detected file type, the file size in bytes, and the upload timestamp.
7. WHEN a CV_Version is created by an upload, THE Candidate_Service SHALL atomically persist the CV_Version together with exactly one Candidate_Timeline entry capturing the upload, the acting Candidate actor identifier, and the timestamp, such that either both are persisted or neither is.
8. THE Candidate_Service SHALL obtain the location of the Object_Storage_Interface from configuration and SHALL NOT expose any internal object-storage address in any response returned to the Frontend.

### Requirement 2: CV file type and size validation

**User Story:** As HasoubLabs, I want CV uploads limited to supported document types within a size bound, so that only parseable files enter the pipeline.

#### Acceptance Criteria

1. THE Candidate_Service SHALL accept a CV upload only WHERE the uploaded file is one of the Accepted_File_Types, namely a PDF document or a DOCX document.
2. THE Candidate_Service SHALL resolve the Maximum_File_Size from configuration as a positive size bound and SHALL apply a documented default Maximum_File_Size WHERE no configuration value is supplied.
3. IF a CV upload presents a file whose type is not one of the Accepted_File_Types, THEN THE Candidate_Service SHALL reject the upload with a validation error identifying the file-type rule and SHALL NOT store any Original_File and SHALL NOT create a CV_Version.
4. IF a CV upload presents a file whose size exceeds the Maximum_File_Size, THEN THE Candidate_Service SHALL reject the upload with a validation error identifying the file-size rule and the applicable Maximum_File_Size and SHALL NOT store any Original_File and SHALL NOT create a CV_Version.
5. IF a CV upload presents an empty file of zero bytes, THEN THE Candidate_Service SHALL reject the upload with a validation error and SHALL NOT store any Original_File and SHALL NOT create a CV_Version.
6. WHEN the Candidate_Service rejects a CV upload under this requirement, THE Candidate_Service SHALL leave every existing CV_Document, CV_Version and Confirmed_CV_Facts unchanged.

### Requirement 3: CV metadata ownership in candidate-service

**User Story:** As an engineer, I want candidate-service to own CV metadata and confirmed facts, so that canonical candidate data stays single-sourced.

#### Acceptance Criteria

1. THE Candidate_Service SHALL own, for each CV_Version, the Original_File reference, the upload metadata, the Parse_Status, the confirmation state, and the Confirmed_CV_Facts once confirmed.
2. THE Candidate_Service SHALL own the CV_Document and SHALL record at all times exactly one current CV_Version for each CV_Document that has at least one CV_Version.
3. THE Candidate_Service SHALL treat the Raw_Extraction and the Structured_Extraction as AI_Matching_Service parsing artifacts and SHALL NOT treat either as canonical candidate data.
4. THE Candidate_Service SHALL persist Confirmed_CV_Facts only as the result of an explicit Candidate confirmation under Requirement 7.
5. THE Candidate_Service SHALL NOT read or write the AI_Matching_Service database or schema directly, and SHALL obtain any required parsing artifact through the AI_Matching_Service published contract via a typed client.
6. THE Candidate_Service SHALL NOT expose any internal AI_Matching_Service address or internal object-storage address in any response returned to the Frontend.

### Requirement 4: Text extraction, OCR fallback and multilingual parsing

**User Story:** As a Candidate, I want my CV parsed accurately regardless of its format or language, so that my information is captured faithfully.

#### Acceptance Criteria

1. WHEN AI_Matching_Service processes a Parse_Job for a CV_Version, THE AI_Matching_Service SHALL produce a Raw_Extraction by extracting the text of the CV_Version's Original_File.
2. IF direct text extraction of a CV_Version yields text below a configured sufficiency threshold, THEN THE AI_Matching_Service SHALL apply OCR_Fallback to produce the Raw_Extraction.
3. THE AI_Matching_Service SHALL process CV content in English, Arabic and Hebrew and SHALL preserve the extracted text of each such CV_Version in the Raw_Extraction.
4. WHEN AI_Matching_Service has a Raw_Extraction for a CV_Version, THE AI_Matching_Service SHALL produce a Structured_Extraction composed of Extracted_Fields, each Extracted_Field carrying a value, a Field_Confidence, and a Field_Provenance referring to the source text in the Raw_Extraction from which the value was derived.
5. THE AI_Matching_Service SHALL include in the Structured_Extraction only Extracted_Fields whose values are traceable to the Raw_Extraction through Field_Provenance, such that no Extracted_Field value is fabricated.
6. THE AI_Matching_Service SHALL obtain every Structured_Extraction through the Model_Client_Interface resolved from configuration, such that selecting the local or cloud implementation of the Model_Client_Interface is a configuration change and not a change to parsing business logic.
7. THE AI_Matching_Service SHALL store the Raw_Extraction and the Structured_Extraction as its own parsing artifacts and SHALL NOT promote either to canonical candidate data.

### Requirement 5: Cross-service parse request and background processing

**User Story:** As an engineer, I want candidate-service to request parsing from ai-matching-service through an approved contract and background worker, so that the services stay decoupled and parsing runs asynchronously.

#### Acceptance Criteria

1. WHEN a CV_Version is created with Parse_Status `Uploaded`, THE Candidate_Service SHALL request a Parse_Job for that CV_Version from AI_Matching_Service through the configured AI_Matching_Service contract via a typed client.
2. WHEN AI_Matching_Service accepts a Parse_Job request, THE AI_Matching_Service SHALL dispatch the Parse_Job onto the Background_Queue_Interface for asynchronous processing by its worker and SHALL report the accepted Parse_Status back to Candidate_Service.
3. THE AI_Matching_Service SHALL process each Parse_Job through its own background worker, such that no sixth microservice is introduced and the parsing workflow is owned by AI_Matching_Service.
4. THE AI_Matching_Service SHALL process a Parse_Job idempotently keyed by the CV_Version, such that processing the same Parse_Job more than once produces the same artifacts and SHALL NOT create duplicate Raw_Extraction or Structured_Extraction records for that CV_Version.
5. WHEN a Parse_Job reaches a terminal processing outcome, THE AI_Matching_Service SHALL report the resulting Parse_Status to Candidate_Service through the approved contract so that Candidate_Service updates the CV_Version's observable Parse_Status.
6. IF the AI_Matching_Service contract does not respond within a configured request timeout not exceeding 30 seconds when Candidate_Service requests a Parse_Job, THEN THE Candidate_Service SHALL treat the parse request as unavailable, SHALL set the CV_Version Parse_Status to `Failed`, and SHALL preserve the Original_File and the upload metadata.
7. THE AI_Matching_Service SHALL dispatch Parse_Jobs through the Background_Queue_Interface resolved from configuration, such that selecting the local or cloud implementation of the Background_Queue_Interface is a configuration change and not a change to parsing business logic.
8. THE Candidate_Service SHALL obtain the address of the AI_Matching_Service contract from configuration and SHALL NOT expose that address in any response returned to the Frontend.

### Requirement 6: Observable parse status lifecycle

**User Story:** As a Candidate, I want to see the status of my CV parsing, so that I know when I can review and confirm it.

#### Acceptance Criteria

1. THE Candidate_Service SHALL represent each CV_Version's Parse_Status as exactly one of `Uploaded`, `Parsing`, `Parsed`, `Confirmed`, `Failed`.
2. THE Candidate_Service SHALL permit a Parse_Status transition only from `Uploaded` to `Parsing`, from `Parsing` to `Parsed`, from `Parsing` to `Failed`, from `Parsed` to `Confirmed`, from `Failed` to `Parsing`, and from `Parsed` to `Parsing`.
3. IF a Parse_Status transition is requested whose originating and resulting Parse_Status pair is not among the permitted transitions in criterion 2, THEN THE Candidate_Service SHALL reject the transition and SHALL leave the Parse_Status unchanged.
4. WHEN a CV_Version's Parse_Status transition is applied, THE Candidate_Service SHALL append exactly one Candidate_Timeline entry capturing the originating Parse_Status, the resulting Parse_Status, the acting actor identifier, and the timestamp.
5. WHEN a Candidate requests the Parse_Status of a CV_Version on the Candidate_Record linked to the Session's Account_Identifier, THE Candidate_Service SHALL return that CV_Version's current Parse_Status.
6. WHILE a CV_Version's Parse_Status is `Uploaded`, `Parsing` or `Failed`, THE Candidate_Service SHALL treat that CV_Version as having no Confirmed_CV_Facts.
7. THE Candidate_Service SHALL treat `Confirmed` as the only Parse_Status under which a CV_Version has Confirmed_CV_Facts, such that no CV-derived data is eligible for later search or matching before a CV_Version reaches `Confirmed`.

### Requirement 7: Candidate reviews, corrects and confirms extracted facts

**User Story:** As a Candidate, I want to review and correct the parsed CV data and explicitly confirm it, so that only accurate facts I approve become part of my record.

#### Acceptance Criteria

1. WHEN a Candidate requests the Structured_Extraction of a CV_Version on the Candidate_Record linked to the Session's Account_Identifier WHILE that CV_Version's Parse_Status is `Parsed`, THE Candidate_Service SHALL return the Extracted_Fields together with each Extracted_Field's value, Field_Confidence and Field_Provenance.
2. WHILE a CV_Version's Parse_Status is `Parsed`, THE Candidate_Service SHALL allow the owning Candidate to submit corrected values for Extracted_Fields before confirmation and SHALL retain the corrected values for that CV_Version.
3. WHEN a Candidate submits an explicit confirmation for a CV_Version whose Parse_Status is `Parsed` through a Session whose Account_Identifier is linked to that CV_Version's Candidate_Record, THE Candidate_Service SHALL persist the confirmed values, including any Candidate corrections, as the Confirmed_CV_Facts for that CV_Version and SHALL set that CV_Version's Parse_Status to `Confirmed`.
4. THE Candidate_Service SHALL NOT create or alter any Confirmed_CV_Facts without an explicit Candidate confirmation, such that no CV parse is accepted automatically.
5. IF a confirmation is submitted for a CV_Version whose Parse_Status is not `Parsed`, THEN THE Candidate_Service SHALL reject the confirmation with a conflict result indicating the current Parse_Status and SHALL leave the Parse_Status and the Confirmed_CV_Facts unchanged.
6. IF a confirmation or a correction is submitted through a Session whose Account_Identifier is not linked to the CV_Version's Candidate_Record, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL leave the Parse_Status and the Confirmed_CV_Facts unchanged.
7. WHEN a CV_Version transitions to `Confirmed`, THE Candidate_Service SHALL atomically persist the Confirmed_CV_Facts together with exactly one Candidate_Timeline entry capturing the confirmation, the acting Candidate actor identifier, and the timestamp, such that either both are persisted or neither is.
8. WHEN a CV_Version reaches `Confirmed`, THE Candidate_Service SHALL treat that CV_Version's Confirmed_CV_Facts as the only CV-derived data eligible for later search and matching.

### Requirement 8: Parsing failure, corrupt files and retry-safe behavior

**User Story:** As a Candidate, I want a failed parse to be recoverable without losing my uploaded CV, so that I can retry rather than start over.

#### Acceptance Criteria

1. IF AI_Matching_Service cannot extract usable text from a CV_Version's Original_File because the file is corrupt or unreadable, THEN THE AI_Matching_Service SHALL report a failed outcome for the Parse_Job and THE Candidate_Service SHALL set that CV_Version's Parse_Status to `Failed`.
2. WHEN a CV_Version's Parse_Status becomes `Failed`, THE Candidate_Service SHALL preserve the Original_File and the upload metadata for that CV_Version unchanged.
3. WHEN a CV_Version's Parse_Status is `Failed`, THE Candidate_Service SHALL allow the owning Candidate to request a retry that transitions the Parse_Status from `Failed` to `Parsing` and dispatches a new Parse_Job for the same CV_Version.
4. IF a Parse_Job for a CV_Version is retried, THEN THE AI_Matching_Service SHALL process it idempotently under Requirement 5 criterion 4, such that the retry produces no duplicate Raw_Extraction, Structured_Extraction, or Confirmed_CV_Facts.
5. WHEN a CV_Version's Parse_Status is `Failed`, THE Candidate_Service SHALL treat that CV_Version as having no Confirmed_CV_Facts and SHALL NOT make any failed-CV data eligible for later search or matching.
6. WHEN a CV_Version's Parse_Status transitions to `Failed`, THE Candidate_Service SHALL append exactly one Candidate_Timeline entry capturing the transition to `Failed`, the acting actor identifier, and the timestamp.

### Requirement 9: CV versioning and re-upload

**User Story:** As a Candidate, I want to upload a newer CV without losing my earlier one, so that my record reflects my latest CV while keeping history.

#### Acceptance Criteria

1. WHEN a Candidate uploads a new CV for a Candidate_Record that already has a CV_Document, THE Candidate_Service SHALL create a new CV_Version under that CV_Document with Parse_Status `Uploaded` and SHALL set the new CV_Version as the current CV_Version.
2. WHEN a new CV_Version becomes the current CV_Version, THE Candidate_Service SHALL preserve every prior CV_Version together with its Original_File, upload metadata and any Confirmed_CV_Facts.
3. WHEN a new CV_Version becomes the current CV_Version, THE Candidate_Service SHALL require explicit Candidate confirmation of the new CV_Version under Requirement 7 before the new CV_Version has Confirmed_CV_Facts.
4. WHILE a newer current CV_Version has not yet reached `Confirmed`, THE Candidate_Service SHALL continue to treat the most recent previously `Confirmed` CV_Version's Confirmed_CV_Facts as the Candidate_Record's current CV-derived facts eligible for later search and matching.
5. WHEN a CV_Version reaches `Confirmed` and is the current CV_Version, THE Candidate_Service SHALL treat that CV_Version's Confirmed_CV_Facts as the Candidate_Record's current CV-derived facts, superseding any prior CV_Version's Confirmed_CV_Facts for eligibility in later search and matching.
6. WHEN a new CV_Version is created by re-upload, THE Candidate_Service SHALL append exactly one Candidate_Timeline entry capturing the re-upload, the resulting current-version change, the acting Candidate actor identifier, and the timestamp.

### Requirement 10: Server-side privacy and access control for CV data

**User Story:** As a Candidate, I want my CV and extracted data kept private to me, so that no other candidate can see them.

#### Acceptance Criteria

1. THE Candidate_Service SHALL enforce every access to a CV_Document, CV_Version, Original_File, Structured_Extraction view, or Confirmed_CV_Facts as a router-level Role check plus a service-layer row-level ownership rule, independently of any Frontend enforcement.
2. WHERE an endpoint returns CV data, WHILE the Session Role is `Candidate`, THE Candidate_Service SHALL apply a service-layer row-level rule that returns only CV data belonging to the Candidate_Record linked to the Session's Account_Identifier and excludes CV data belonging to any other Candidate_Record.
3. IF a Session whose Role is `Candidate` requests CV data that does not belong to the Candidate_Record linked to that Session's Account_Identifier, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL NOT return that CV data.
4. WHERE an endpoint returns CV data, WHILE the Session Role is `HL_Admin`, THE Candidate_Service SHALL return CV data regardless of the owning Account_Identifier.
5. THE Candidate_Service SHALL serve an Original_File only through the Object_Storage_Interface using a time-limited presigned-style access that is granted only after the row-level ownership or HL_Admin rule in this requirement passes.
6. THE Candidate_Service SHALL represent the Candidate-facing and HL_Admin-facing CV data as separate response shapes rather than one shape with fields blanked out.
7. IF a request for CV data presents no authenticated Session, THEN THE Candidate_Service SHALL reject the request with an unauthenticated result and SHALL NOT return any CV data.
8. THE Candidate_Service SHALL enforce all access rules in this requirement server-side, independently of any Frontend enforcement.

### Requirement 11: Local development without AWS and future cloud compatibility

**User Story:** As an engineer, I want the CV pipeline to run entirely locally, so that I can develop and test it without an AWS account while staying compatible with later cloud integration.

#### Acceptance Criteria

1. THE Platform SHALL access object storage, background queueing and model inference solely through the Object_Storage_Interface, the Background_Queue_Interface and the Model_Client_Interface, each resolved from configuration.
2. WHERE configuration selects the local implementations, THE Platform SHALL store and serve the Original_File through a local object store, dispatch and process Parse_Jobs through a local queue, and produce the Structured_Extraction through a local model stub or recorded fixtures, without requiring any AWS account or resource.
3. THE Platform SHALL provision no AWS resource as part of this feature.
4. WHERE configuration selects a cloud implementation of an interface, THE Platform SHALL use that implementation without any change to the CV upload, parsing, status, confirmation or versioning business logic.
5. THE Platform SHALL document every configuration setting that selects an interface implementation in the owning service's `.env.example`.
6. THE Platform SHALL expose the same observable upload, Parse_Status, review, confirmation and versioning behavior regardless of whether the local or cloud implementation of any interface is selected.

### Requirement 12: Frontend CV upload, status, review and confirmation

**User Story:** As a Candidate, I want to upload, track, review and confirm my CV in the interface in my language, so that the whole flow is clear and usable.

#### Acceptance Criteria

1. THE Frontend SHALL provide a CV upload control on the Candidate's own record that submits the file to the Platform through the single public API origin.
2. WHEN the Platform rejects a CV upload for a file-type or file-size violation, THE Frontend SHALL display a localized validation message identifying the violated rule.
3. THE Frontend SHALL display the current Parse_Status of the Candidate's current CV_Version, reflecting the `Uploaded`, `Parsing`, `Parsed`, `Confirmed` and `Failed` states.
4. WHILE a CV_Version's Parse_Status is `Parsed`, THE Frontend SHALL present the Extracted_Fields with their Field_Confidence and Field_Provenance, allow the Candidate to correct values, and present an explicit confirmation action.
5. WHEN a CV_Version's Parse_Status is `Failed`, THE Frontend SHALL present a localized failure message and a retry action.
6. THE Frontend SHALL render every user-facing string in this feature through i18n keys with English, Arabic and Hebrew entries and SHALL NOT hard-code any display string.
7. THE Frontend SHALL render the CV upload, status, review and confirmation views correctly in right-to-left layout for Arabic and Hebrew.
8. THE Frontend SHALL rely on the Platform's server-side authorization and SHALL NOT be the sole enforcement of any CV data access rule.

## Out of Scope

- Authentication, accounts, Roles and Sessions (owned by `auth-and-roles`,
  spec 1).
- Candidate registration, the candidate lifecycle state machine and the
  candidate review process (owned by `candidate-registration-and-review`,
  spec 2).
- Job matching, suitability scoring, embeddings, semantic search, CV guidance
  and AI-assisted candidate search (owned by `matching-and-scoring`, spec 10).
  This feature only makes Confirmed_CV_Facts eligible for that later work.
- The full candidate file view, two-tier admin notes and the view audit log
  (owned by `candidate-file-and-admin-notes`, spec 6).
- Transactional email templates, batching and delivery mechanics (owned by
  `transactional-email`, spec 3).
- Applications, jobs, threads, one-on-one scheduling and the admin dashboard
  (owned by their respective specs).
- AWS infrastructure and the cloud implementations of the
  Object_Storage_Interface, Background_Queue_Interface and Model_Client_Interface
  (owned by `infra-baseline`, spec 12).

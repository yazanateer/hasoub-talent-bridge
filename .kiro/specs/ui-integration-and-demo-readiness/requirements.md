# Requirements Document

**Status:** approved (2026-11-23)

## Introduction

Specs 1 to 10 are implemented and their backends largely work, but the
Platform cannot yet be demonstrated through the UI as one product. The Frontend
has no sign-up, email-verification or password-reset screens; the session is
dropped instead of renewed when the access token expires; a newly Registered
Candidate cannot be found by an HL_Admin (the existing Review_Queue lists only
`Under_Review` records); most pages are reachable only by typing a URL; the
language switcher exists only on the placeholder home page; pages share no
common layout; and a fresh local checkout has no complete configuration or
sample data for a three-role demo.

This feature connects the existing functionality into one coherent,
professional experience before `admin-dashboard-and-analytics` (spec 11). It
adds no new domain behaviour. It adds the missing authentication screens, a
persistent role-aware application shell, a small shared set of page patterns,
an HL_Admin view of newly Registered Candidates, an HL_Admin scheduling
overview, an audit of every existing page, and a local demo setup.

Owning services: the Frontend owns almost all of the work.
`identity-service` is consumed through its existing authentication contract.
`candidate-service` owns the candidate lifecycle and receives the one
additive read contract this feature needs (listing Candidate_Records by
Lifecycle_State, requirement 6). Each service's `.env.example` and the local
seed flow (requirement 12) are touched for configuration and sample data only.

### Assumptions

- The user stated that screenshots were attached as the visual source of truth.
  No screenshot is available to the author of this document, so the visual
  direction follows the textual description in requirement 9 only. If
  screenshots are supplied later, `design.md` reconciles them with
  requirement 9 and any conflict is raised before approval.
- No project readiness audit document exists in `docs/` or elsewhere in the
  repository. Requirement 11 therefore makes the page audit a deliverable of
  this feature.
- The existing identity-service endpoints for registration, email
  verification, resending verification, password-reset request and
  confirmation, token refresh, login, logout and current-account lookup are
  sufficient. Email links already point to `/verify-email?token=…` and
  `/reset-password?token=…` on the Frontend origin.
- Navigation is a usability aid only. Authorization stays server-side and the
  Frontend never relies on hidden menu entries for access control.

### Scope boundaries

In scope:

- Account registration, email verification, password-reset request and
  completion screens, and session renewal.
- A persistent application shell with role-aware navigation, the language
  switcher and account menu.
- A small shared set of page patterns (requirement 9) applied to new pages and
  to existing pages that the audit marks for alignment.
- HL_Admin discovery of Registered Candidates and an HL_Admin scheduling
  overview.
- Navigation entries for Candidate Matches and for the existing HL_Admin
  matching and ranking pages.
- An audit of all existing pages and the resulting integration work.
- Local environment reconciliation and a demo seed flow.

Out of scope:

- Dashboard, pipeline board, analytics and CSV export
  (`admin-dashboard-and-analytics`, spec 11).
- AWS infrastructure and cloud implementations (`infra-baseline`, spec 12).
- New microservices, new AI capabilities, and any change to the matching,
  scoring, scheduling, threads, applications or notes domain logic.
- A rewrite of working pages. Pages are integrated and visually aligned, not
  rebuilt.
- Optimisation of job-event handling, unless a demo flow cannot work without
  it.

## Glossary

- **Platform**: The Hasoub Talent Bridge system as a whole.
- **Frontend**: The single-page web application of the Platform.
- **Identity_Service**: The `identity-service` backend; source of truth for
  accounts, authentication, Roles and sessions.
- **Candidate_Service**: The `candidate-service` backend; source of truth for
  Candidate_Records and the candidate lifecycle.
- **Role**: One of `HL_Admin`, `Candidate`, `Referrer`.
- **HL_Admin**, **Candidate**, **Referrer**: An Account holding the
  corresponding Role.
- **Visitor**: A person with no signed-in Session.
- **Session**: The authenticated context of a signed-in Account, made of an
  access credential with a limited lifetime and a renewal credential.
- **Candidate_Record**: The Candidate_Service record of a Candidate, with a
  Lifecycle_State.
- **Lifecycle_State**: One of `Registered`, `Under_Review`,
  `One_on_One_Scheduled`, `Approved_Active`, `Placed`, `Declined`.
- **Review_Queue**: The existing HL_Admin list of Candidate_Records whose
  Lifecycle_State is `Under_Review`.
- **New_Registrations_View**: The HL_Admin page listing Candidate_Records whose
  Lifecycle_State is `Registered` (requirement 6).
- **Candidate_Directory**: The HL_Admin page listing Candidate_Records of any
  Lifecycle_State with search and a Lifecycle_State filter (requirement 6).
- **Scheduling_Overview**: The HL_Admin page listing one-on-one meetings
  (requirement 7).
- **App_Shell**: The persistent frame around every signed-in page: header,
  navigation, content area.
- **Navigation_Entry**: A link in the App_Shell navigation to one destination.
- **Page_Header**: The title area of a page: title, optional breadcrumbs,
  optional description, and the page's primary actions.
- **Status_Badge**: A compact label showing a state (for example Lifecycle_State,
  job status, application status), with text and not colour alone.
- **Page_State**: One of loading, empty, error, or populated content.
- **Page_Audit**: The classification of every existing page (requirement 11).
- **Audit_Class**: One of `keep as-is`, `small visual cleanup`,
  `navigation integration required`, `layout alignment required`,
  `missing page`.
- **Demo_Dataset**: The sample accounts and records created by the local demo
  seed flow (requirement 12).
- **Supported_Language**: English, Arabic or Hebrew.
- **Narrow_Viewport**: A viewport 640 CSS pixels wide or less.

## Requirements

### Requirement 1: Account registration screen

**User Story:** As a Visitor, I want to create a Candidate or Referrer account from the Frontend, so that I can start using the Platform without help from HL.

#### Acceptance Criteria

1. THE Frontend SHALL provide a registration screen with an email field, a password field and a Role choice limited to Candidate and Referrer, reachable by one link from the sign-in screen and one link from the public landing page.
2. WHEN a Visitor submits the registration screen with an email address that has valid syntax and is at most 254 characters, a password that satisfies the Identity_Service password policy, and a chosen Role, THE Frontend SHALL send the registration to Identity_Service, SHALL show a pending state on the submit control until the response arrives, and, on acceptance, SHALL replace the form with a confirmation stating the address to which a verification email was sent.
3. THE Frontend SHALL NOT offer the HL_Admin Role on the registration screen.
4. IF the email field is empty, is longer than 254 characters or has invalid syntax when the Visitor submits, THEN THE Frontend SHALL show an error message on the email field, SHALL NOT send the registration, and SHALL keep the entered values.
5. IF the password does not satisfy the Identity_Service password policy when the Visitor submits, THEN THE Frontend SHALL show a message on the password field naming each unmet rule, SHALL NOT send the registration, and SHALL keep the entered email and Role.
6. IF Identity_Service reports that the email address is already registered, THEN THE Frontend SHALL show a message on the email field stating that the address cannot be used, SHALL keep the entered email and Role, SHALL clear the password field, and SHALL re-enable the submit control.
7. IF the registration request fails for any reason other than an already-registered email (including no response within 30 seconds), THEN THE Frontend SHALL show a form-level error message with a retry control, SHALL keep the entered email and Role, and SHALL re-enable the submit control.
8. WHILE the confirmation is shown, THE Frontend SHALL offer an action to resend the verification email and a link to the sign-in screen.
9. WHEN a Visitor activates the resend action, THE Frontend SHALL request a new verification email from Identity_Service for the confirmed address and SHALL show an acknowledgement that is identical whether or not the address is registered.
10. WHEN a Visitor activates the resend action, THE Frontend SHALL disable the resend action until the request finishes, so that a single activation sends one request.

### Requirement 2: Email verification screen

**User Story:** As a Visitor who received a verification email, I want the link to verify my account, so that I can sign in.

#### Acceptance Criteria

1. WHEN a Visitor opens the verification link in the form `/verify-email?token=<token>` with a non-empty token, THE Frontend SHALL send the token to Identity_Service exactly once per page load and SHALL show a progress indicator until Identity_Service responds or 15 seconds elapse.
2. WHEN Identity_Service accepts the token, THE Frontend SHALL replace the progress indicator with a success message and a link to the sign-in screen.
3. IF Identity_Service rejects the token as invalid, expired or already used, THEN THE Frontend SHALL replace the progress indicator with a message stating that the link cannot be used and SHALL show a form that accepts an email address and requests a new verification email.
4. IF the verification link has no token or an empty token, THEN THE Frontend SHALL show the same message and the same request form as for an invalid token and SHALL send no verification request.
5. IF the verification request fails because Identity_Service is unreachable, returns a server error, or does not respond within 15 seconds, THEN THE Frontend SHALL replace the progress indicator with an error message stating that verification could not be completed and SHALL offer a retry action that resends the same token.
6. WHEN a Visitor submits the request form with a valid email address, THE Frontend SHALL request a new verification email from Identity_Service and SHALL show an acknowledgement that does not reveal whether the address is registered.
7. IF a Visitor submits the request form with an empty or malformed email address, THEN THE Frontend SHALL show a validation message on the email field and SHALL send no request.
8. IF the sign-in attempt of an unverified Account fails with the verification-required result, THEN THE Frontend SHALL show on the sign-in screen a message stating that the email address is not verified and an action to resend the verification email.
9. THE Frontend SHALL show every message, label and action of the verification screen in the selected Supported_Language.

### Requirement 3: Password reset screens

**User Story:** As a Visitor who forgot my password, I want to reset it from a link I receive by email, so that I can regain access.

#### Acceptance Criteria

1. THE Frontend SHALL provide a password-reset request screen reachable from the sign-in screen.
2. WHEN a Visitor submits a syntactically valid email address of at most 254 characters on the password-reset request screen, THE Frontend SHALL send the request to Identity_Service and SHALL show the same acknowledgement, with identical text, whether or not the address is registered.
3. IF the email address on the password-reset request screen is empty or not a syntactically valid email address, THEN THE Frontend SHALL show a message on the email field and SHALL NOT send the request.
4. IF the password-reset request fails because Identity_Service is unreachable or returns an error other than a validation rejection, THEN THE Frontend SHALL show a retryable error message, SHALL keep the entered email address, and SHALL NOT show the acknowledgement.
5. WHEN a Visitor opens the link in the form `/reset-password?token=<token>` with a non-empty token, THE Frontend SHALL show a form with a new-password field and a confirm-password field without sending a request to Identity_Service.
6. IF the new-password field and the confirm-password field contain different values on submission, THEN THE Frontend SHALL show a mismatch message on the confirm-password field and SHALL NOT send the request.
7. IF the matching passwords do not satisfy the Identity_Service password rules, THEN THE Frontend SHALL show the unmet rule next to the new-password field and SHALL NOT send the request.
8. WHEN a Visitor submits matching passwords that satisfy the Identity_Service password rules, THE Frontend SHALL send the token and the new password to Identity_Service and SHALL show a progress indicator and disable the submit action until the result is known.
9. WHEN Identity_Service accepts the token and the new password, THE Frontend SHALL show a success message and a link to the sign-in screen, and SHALL NOT keep the entered passwords in the form.
10. IF Identity_Service rejects the token as invalid or expired, THEN THE Frontend SHALL show a message stating the link cannot be used and SHALL link to the password-reset request screen.
11. IF the reset link has no token or an empty token, THEN THE Frontend SHALL show the same message and link as for an invalid token, without sending a request to Identity_Service.
12. IF the reset submission fails because Identity_Service is unreachable or returns an error other than rejection of the token or of the password rules, THEN THE Frontend SHALL show a retryable error message and SHALL keep the form available for resubmission with the same token.

### Requirement 4: Session renewal and landing

**User Story:** As a signed-in user, I want my session to continue while I work and to land on a useful page after sign-in, so that I am not interrupted or lost.

#### Acceptance Criteria

1. WHEN the Frontend receives an authentication failure for a request made with an expired access credential, THE Frontend SHALL request a new access credential from Identity_Service using the renewal credential, and, on success, SHALL repeat the failed request exactly once with the new credential and return its result to the caller.
2. IF the repeated request also fails with an authentication failure, THEN THE Frontend SHALL NOT request another renewal for that request and SHALL end the Session as specified in criterion 4.
3. WHILE a renewal request is in progress, THE Frontend SHALL hold every other request that needs renewal until the renewal finishes, SHALL send at most one renewal request at a time, and SHALL repeat each held request once with the new access credential.
4. IF the renewal request is rejected by Identity_Service, THEN THE Frontend SHALL end the Session, SHALL remove both credentials from the browser, SHALL show the sign-in screen with a message that the session expired, and, after the next successful sign-in, SHALL open the page the user was on when the Session ended.
5. IF the renewal request fails because Identity_Service is unreachable or returns a server error, THEN THE Frontend SHALL keep the Session and both credentials, SHALL show a retryable error message on the page, and SHALL NOT show the sign-in screen.
6. WHEN a user signs out, THE Frontend SHALL request revocation of the renewal credential from Identity_Service and SHALL remove both credentials from the browser, including when the revocation request fails.
7. WHEN a user signs in successfully and no return location is stored, THE Frontend SHALL open the landing page of the user's Role: the Candidate landing page for a Candidate, the Referrer landing page for a Referrer, and the Admin landing page for an HL_Admin.
8. WHEN a user signs in successfully and a stored return location exists, THE Frontend SHALL open that location, and SHALL open the landing page of the user's Role instead if the user's Role is not permitted to view it.
9. WHEN a signed-in user opens the public landing page, THE Frontend SHALL redirect that user to the landing page of the user's Role.
10. WHEN a signed-in Candidate who has no Candidate_Record opens the Candidate landing page, THE Frontend SHALL direct the Candidate to the candidate registration form.
11. WHEN a Visitor opens the public landing page, THE Frontend SHALL show the Platform name, a one-sentence purpose statement, and links to sign in and to register, and SHALL NOT call the backend health endpoint for display.

### Requirement 5: Persistent application shell

**User Story:** As a signed-in user, I want one consistent frame around every page, so that I always know where I am and how to move elsewhere.

#### Acceptance Criteria

1. WHILE a Session exists, THE App_Shell SHALL wrap every signed-in page with a header and a navigation area, and SHALL show the page content in the content area.
2. THE App_Shell header SHALL show the Platform name, the language switcher, and an account menu that contains the signed-in email address, the Role label, a link to the account page and a sign-out action.
3. THE Frontend SHALL offer exactly three choices in the language switcher (English, Arabic and Hebrew) and SHALL indicate the current selection with text and not colour alone.
4. WHEN a user selects a Supported_Language, THE Frontend SHALL switch every visible string on the current page within 1 second and without a page reload, and SHALL set the page direction to right-to-left for Arabic and Hebrew and to left-to-right for English.
5. WHEN a user selects a Supported_Language, THE Frontend SHALL store the choice in the browser and SHALL apply it on the next visit from the same browser before the first page content is shown.
6. IF no stored language choice exists on a visit, THEN THE Frontend SHALL show English.
7. THE Frontend SHALL show the language switcher on the sign-in, registration, email verification, password-reset and public landing screens, outside the App_Shell navigation.
8. WHILE the viewport is wider than a Narrow_Viewport, THE App_Shell SHALL keep the navigation visible beside the content area.
9. WHILE the viewport is a Narrow_Viewport, THE App_Shell SHALL hide the navigation behind a menu control that has a text label for assistive technology and that opens and closes the navigation.
10. WHEN a user closes the navigation on a Narrow_Viewport by activating the menu control, pressing the Escape key, or selecting a Navigation_Entry, THE App_Shell SHALL hide the navigation, and, for the menu control and the Escape key, SHALL return keyboard focus to the menu control.
11. WHEN a user navigates to a page, THE App_Shell SHALL mark the Navigation_Entry for that page as the current page, both visually and through the current-page state exposed to assistive technology, and SHALL mark no other Navigation_Entry as current.
12. WHEN a user navigates to a page, THE Frontend SHALL set the browser tab title to the page title followed by the Platform name, both in the current Supported_Language.
13. THE App_Shell SHALL make a "skip to main content" control the first focusable element, and WHEN a user activates it, THE Frontend SHALL move keyboard focus to the content area.
14. IF a signed-in user opens a page whose route is not permitted for the user's Role, THEN THE Frontend SHALL show the not-authorized page inside the App_Shell, SHALL keep that user's own navigation visible, and SHALL NOT request the data of the forbidden page.
15. IF a user opens an address that matches no page, THEN THE Frontend SHALL show a not-found page with a link to the landing page of the user's Role, or to the public landing page when the user is a Visitor.

### Requirement 6: HL_Admin discovery of new candidates

**User Story:** As an HL_Admin, I want to see newly Registered Candidates and move them into review, so that no registration waits unseen.

#### Acceptance Criteria

1. THE Candidate_Service SHALL provide HL_Admin-only read access to Candidate_Records that can be filtered by at most one Lifecycle_State and searched by a case-insensitive substring of the candidate name of 1 to 100 characters, returned ordered by registration time ascending with the Candidate_Record identifier as tie-breaker, in pages of 25 by default and no more than 100 per page.
2. IF a request for that list comes from a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL return no Candidate_Record data.
3. THE Frontend SHALL provide the New_Registrations_View as a Navigation_Entry for HL_Admin, showing each Registered Candidate_Record with name, location, years of experience and registration date and time formatted for the current Supported_Language, ordered oldest first, and showing a "not provided" text in place of any empty field.
4. WHEN an HL_Admin activates "Move to review" on a Candidate_Record in the New_Registrations_View, THE Frontend SHALL disable that action for that Candidate_Record until the result is known, SHALL invoke the existing Registered-to-Under_Review transition of Candidate_Service, and SHALL NOT implement any transition rule of its own.
5. WHEN the transition succeeds, THE Frontend SHALL remove the Candidate_Record from the New_Registrations_View, SHALL decrease the Navigation_Entry badge count by one, and SHALL show a confirmation naming the Candidate and linking to the Review_Queue.
6. IF the transition is rejected because the Lifecycle_State changed in the meantime, THEN THE Frontend SHALL show the current Lifecycle_State of that Candidate_Record as a Status_Badge, SHALL refresh the list, and SHALL NOT show the success confirmation.
7. THE Frontend SHALL show the total count of Registered Candidate_Records as a badge on the New_Registrations_View Navigation_Entry, showing the exact number from 1 to 99, showing "99+" above 99, and showing no badge when the count is 0.
8. THE Frontend SHALL provide the Candidate_Directory as a Navigation_Entry for HL_Admin, with a text search, a Lifecycle_State filter offering all six Lifecycle_States plus "All", and a Status_Badge per row, where each row links to the existing admin Candidate_Record and candidate-file pages and the list is paged in pages of 25.
9. WHEN the list of Registered Candidate_Records is empty, THE Frontend SHALL show an empty state stating that no new registrations are waiting and linking to the Review_Queue.
10. THE Frontend SHALL show the same Lifecycle_State labels and Status_Badge styling for a Candidate_Record on the New_Registrations_View, the Review_Queue, the Candidate_Directory and the admin Candidate_Record page.
11. THE Candidate_Service SHALL return in the list contract the same admin-only fields as the existing admin Candidate_Record and SHALL record views of Candidate_Records under the existing view-audit rules.
12. IF the transition fails for any reason other than a changed Lifecycle_State, THEN THE Frontend SHALL keep the Candidate_Record in the New_Registrations_View with its Lifecycle_State unchanged, SHALL show a retryable error message, and SHALL re-enable the "Move to review" action.
13. IF the list request of the New_Registrations_View or the Candidate_Directory fails, THEN THE Frontend SHALL show a retryable error state in place of the list, and WHILE that request is in progress THE Frontend SHALL show a loading state in place of the list.
14. IF the search text and Lifecycle_State filter of the Candidate_Directory match no Candidate_Record, THEN THE Frontend SHALL show an empty state stating that no candidates match and offering an action that clears the search text and resets the filter to "All".

### Requirement 7: HL_Admin scheduling overview

**User Story:** As an HL_Admin, I want one place to see upcoming and unresolved one-on-one meetings, so that I can reach scheduling without opening each candidate.

#### Acceptance Criteria

1. THE Frontend SHALL provide the Scheduling_Overview as a Navigation_Entry for HL_Admin.
2. WHEN an HL_Admin opens the Scheduling_Overview, THE Frontend SHALL request the meetings from the existing Candidate_Service meeting-listing contract and SHALL list each returned meeting with the candidate name, the scheduled time converted to the viewer's time zone, the meeting status as a Status_Badge, and a link to the admin Candidate_Record page of that Candidate.
3. WHEN the Scheduling_Overview lists meetings, THE Frontend SHALL show meetings that await an outcome write-up (meetings whose scheduled time has passed and for which no one-on-one outcome write-up has been recorded) in a separate section with a visible heading above all other meetings, ordered oldest scheduled time first, and SHALL show all other meetings in a section below it with a visible heading, ordered by scheduled time with the soonest first.
4. WHEN an HL_Admin selects a meeting, THE Frontend SHALL open the existing admin scheduling panel of that meeting's Candidate_Record.
5. WHEN the meeting-listing contract returns no meetings, THE Frontend SHALL show an empty Page_State with a text explanation that no one-on-one meetings exist.
6. WHILE the meeting-listing request is in flight, THE Frontend SHALL show a loading Page_State.
7. IF the meeting-listing request fails, THEN THE Frontend SHALL show an error Page_State with a retry control, SHALL NOT show raw error codes or technical messages, and SHALL show no previously loaded meetings as current.
8. IF the existing meeting-listing contract cannot supply a value that the Scheduling_Overview needs, THEN THE Frontend SHALL omit the column for that value, SHALL NOT add any scheduling behaviour, and the gap SHALL be recorded in `design.md`.
9. IF a request for the meeting list comes from a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL return no meeting.

### Requirement 8: Role-aware navigation

**User Story:** As a Candidate, HL_Admin or Referrer, I want the navigation to list everything I can do, so that I reach every feature without typing a URL.

#### Acceptance Criteria

1. WHILE a Session exists, THE App_Shell SHALL show the Navigation_Entries defined for the Role of that Session and SHALL show no Navigation_Entry defined only for another Role.
2. WHILE a Candidate Session exists, THE App_Shell SHALL show exactly these Navigation_Entries, in this order: Home, My profile, My file, My CV, Jobs, My applications, My matches, My one-on-one, Threads.
3. WHILE an HL_Admin Session exists, THE App_Shell SHALL show exactly these Navigation_Entries, in this order: Admin home, New registrations, Review queue, Candidates, Scheduling, Jobs, Referrers, Applications, Candidate search and ranking, Deletion requests.
4. WHILE a Referrer Session exists, THE App_Shell SHALL show exactly these Navigation_Entries, in this order: Home, My profile, My referral jobs, Threads.
5. WHILE a Referrer's Account has not been approved by an HL_Admin, THE App_Shell SHALL keep the Referrer's job Navigation_Entries visible, SHALL mark each as unavailable with visible text stating the reason that is also exposed to assistive technology, and SHALL make each open the page that explains the approval state.
6. WHILE the existing server-side rule does not permit a Candidate to browse jobs or apply, THE App_Shell SHALL keep the Candidate's Jobs and My applications Navigation_Entries visible, SHALL mark each as unavailable with visible text stating the reason that is also exposed to assistive technology, and SHALL make each open the page that explains why the feature is not yet available.
7. WHILE a child page of a Navigation_Entry's destination is open, THE App_Shell SHALL mark that parent Navigation_Entry as the current page visually and for assistive technology.
8. THE Frontend SHALL offer, on the HL_Admin Candidate_Record page, links to that Candidate's file, scheduling panel and candidate thread.
9. THE Frontend SHALL offer, on the HL_Admin Referrer account page, a link to that Referrer's thread.
10. THE Frontend SHALL show breadcrumbs, with every ancestor page linking to its page, on every page that is opened from another page's list or detail view and that has no Navigation_Entry of its own.
11. THE Frontend SHALL NOT show, on the existing account page and on the admin home page, any link whose destination is also a Navigation_Entry for the signed-in Role.
12. IF a signed-in user opens a page by address for which the user's Role has no Navigation_Entry or defined child page, THEN THE Frontend SHALL show the not-authorized page and SHALL NOT request data for that page from any backend service.
13. IF a request to a backend service is made without a permitted Role or without row-level access to the requested record, THEN THE backend service SHALL reject the request and SHALL return no record data, regardless of the Navigation_Entries the Frontend shows.
14. THE Frontend SHALL NOT show a Navigation_Entry for the admin dashboard, pipeline or analytics to any Role.
15. WHEN a user activates a Navigation_Entry by pointer or keyboard, THE Frontend SHALL open that entry's destination page, and each Navigation_Entry label SHALL be shown in the current Supported_Language.

### Requirement 9: Application UI system

**User Story:** As a user of any Role, I want every page to look and behave consistently, so that the Platform feels like one professional product.

#### Acceptance Criteria

1. THE Frontend SHALL render a shared Page_Header on every signed-in page, containing the page title, breadcrumbs only where the page has a parent page, a description only where the page defines one, and the page's primary actions placed at the end of the title row (the right edge in left-to-right languages, the left edge in right-to-left languages).
2. THE Frontend SHALL apply to every signed-in page the same maximum content width, the same spacing scale and the same heading scale, so that the page title, the section headings and the vertical gaps between sections have identical font sizes and measurements on any two pages of the same kind.
3. THE Frontend SHALL present tabular data in a shared table pattern with a header row, a separator between rows and start-aligned text, and SHALL mirror the column order and text alignment when the Supported_Language is right-to-left.
4. WHEN a table is shown on a Narrow_Viewport, THE Frontend SHALL either scroll the table horizontally inside its own region or stack each row's cells vertically, and SHALL NOT scroll the page body horizontally.
5. THE Frontend SHALL present list filters and search in one shared toolbar above the list, giving each control a visible label or an accessible name, and including a control that resets all filters and the search text to their default values.
6. THE Frontend SHALL show every Lifecycle_State, job status, application status, referrer approval state, meeting status, CV status and match band value as a Status_Badge that contains the state's text label and has a visual style that differs from the style of every other value of the same state type.
7. THE Frontend SHALL group related content in bordered panels, each with a heading and all with the same border style, and SHALL NOT use gradients, stacked shadows or animation for decoration.
8. WHILE a page's data request is in flight, THE Frontend SHALL show a loading Page_State in place of the page content and SHALL announce the loading state to assistive technology without moving keyboard focus.
9. WHEN a page's data request succeeds with zero items, THE Frontend SHALL show an empty Page_State containing a text explanation of why nothing is shown and, where the user's Role can create or start the missing item, the action to do so.
10. IF a page's data request fails, THEN THE Frontend SHALL show an error Page_State containing a plain-language message and a retry control, SHALL NOT show error codes, stack traces or technical messages, and SHALL send a new request when the retry control is activated.
11. THE Frontend SHALL present every form with a visible label per field, a required marking on every required field, helper text for every field that has a validation rule, an inline error message next to each invalid field, a form-level error area, and a submit control.
12. WHEN a form is submitted, THE Frontend SHALL show a pending state on the submit control until the request resolves and SHALL send no second request if the submit control is activated again while the first request is in flight.
13. IF a form submission fails, THEN THE Frontend SHALL show the failure in the form-level error area and SHALL keep every value the user entered.
14. WHEN a user activates an action that is destructive or hard to reverse, THE Frontend SHALL open a modal dialog that names the object and the action, has a confirm control labelled with the action's name, and has a cancel control, and SHALL perform the action only after the confirm control is activated.
15. WHEN a confirmation dialog opens, THE Frontend SHALL move keyboard focus into the dialog, and WHEN it closes by confirmation, cancellation or the Escape key, THE Frontend SHALL return focus to the control that opened it.
16. WHEN the Escape key is pressed while a confirmation dialog is open, THE Frontend SHALL close the dialog without performing the action.
17. WHEN an action completes or fails, THE Frontend SHALL show a status message stating the outcome, SHALL announce it to assistive technology, SHALL keep it visible for at least 5 seconds unless the user dismisses it, and SHALL keep the rest of the page operable while it is shown.
18. THE Frontend SHALL render all text of every Supported_Language, including Latin, Arabic and Hebrew characters, in a typeface that contains glyphs for those characters, with no missing-glyph placeholder shown for any character in the locale files.
19. THE Frontend SHALL use neutral surface colours and a single accent colour, SHALL show the Hasoub Talent Bridge name in the App_Shell header, and SHALL NOT display the name, logo or assets of any third-party product.
20. WHEN a page is shown on a Narrow_Viewport, THE Frontend SHALL show all page content and actions without horizontal scrolling of the page body and with every interactive control having a touch target of at least 44 by 44 CSS pixels.

### Requirement 10: Accessibility and right-to-left correctness

**User Story:** As a user relying on keyboard, assistive technology or a right-to-left language, I want every screen to work for me, so that I can use the Platform fully.

#### Acceptance Criteria

1. THE Frontend SHALL allow every interactive element on every page to be reached and operated with the keyboard alone, with a tab order that follows the visual order of the elements in both left-to-right and right-to-left directions and with no keyboard trap, meaning focus can always be moved out of any element using only standard keys (Tab, Shift+Tab, Escape).
2. WHEN an element receives keyboard focus, THE Frontend SHALL show a visible focus indicator with a contrast ratio of at least 3:1 against the adjacent colours.
3. THE Frontend SHALL render text and Status_Badge text with a contrast ratio of at least 4.5:1 for normal text (below 18 pt, or below 14 pt bold) and at least 3:1 for large text and for the boundaries of interface components.
4. THE Frontend SHALL associate every form control with a programmatic label and SHALL associate every inline error message with its control.
5. WHEN an inline error message appears for a form control, THE Frontend SHALL announce the message to assistive technology without moving focus away from the user's current position, except that WHEN a form submission fails validation, THE Frontend SHALL move focus to the first invalid control.
6. THE Frontend SHALL give every icon-only control an accessible name in the selected Supported_Language.
7. THE Frontend SHALL provide landmark regions for header, navigation and main content on every signed-in page, and SHALL provide exactly one level-one heading on every page.
8. WHILE the direction is right-to-left, THE Frontend SHALL mirror the App_Shell, the navigation placement, the Page_Header primary-action alignment, the breadcrumb order and every directional icon, so that each of these appears as the mirror image of its left-to-right layout.
9. WHILE the direction is right-to-left, THE Frontend SHALL display email addresses, URLs, identifiers and numbers as left-to-right runs inside right-to-left text, with their characters in the same order as in left-to-right mode.
10. THE Frontend SHALL NOT convey any state or meaning by colour alone; every colour-coded item SHALL also carry text, an icon with an accessible name, or a pattern.
11. THE Frontend SHALL take every user-facing string, including page titles, Navigation_Entry labels, Status_Badge labels, form messages and accessible names, from the translation files, and SHALL have a matching key in the English, Arabic and Hebrew files for every key used.
12. IF a translation key is missing in the selected Supported_Language, THEN THE Frontend SHALL show the English text for that key and SHALL NOT show the key itself.

### Requirement 11: Existing page audit and integration

**User Story:** As a maintainer, I want every existing page classified and brought into the shell, so that integration is complete and no rewrite is needed.

#### Acceptance Criteria

1. THE Page_Audit SHALL list every existing Frontend page and route with exactly one entry per route, and each entry SHALL state the route, the Role or Roles allowed to open it, exactly one Audit_Class, the Navigation_Entry or parent page through which it is reached, and the work needed (stated as "none" for `keep as-is`).
2. THE Page_Audit SHALL be stored in this spec's folder and SHALL be approved together with `design.md` before the first implementation task starts.
3. THE Page_Audit SHALL include the Candidate Matches page, the admin job ranking page and the admin search page, and SHALL record for each the Navigation_Entry or parent page that links to it.
4. THE Page_Audit SHALL record as `missing page` every screen required by requirements 1, 2, 3, 6 and 7 and the not-found page.
5. WHEN a page is classified `navigation integration required`, THE Frontend SHALL make the page reachable by activating a Navigation_Entry or a link on the parent page named in the Page_Audit, without typing its address.
6. THE Frontend SHALL make every page that specs 1 to 10 added reachable from a Navigation_Entry or from a link on another page, so that no page of those specs is reachable only by typing its address.
7. WHEN a page is classified `layout alignment required` or `small visual cleanup`, THE Frontend SHALL render the page inside the App_Shell with the shared Page_Header and the patterns of requirement 9.
8. WHEN a page is classified `layout alignment required` or `small visual cleanup`, THE Frontend SHALL keep the page's requests, response handling and displayed data unchanged, and every existing test assertion for that page SHALL pass without modification.
9. WHILE a Candidate is signed in, THE Frontend SHALL show the Candidate Matches page as a Navigation_Entry.
10. WHILE an HL_Admin is signed in, THE Frontend SHALL show a Navigation_Entry labelled "Candidate search and ranking" and SHALL link the existing job ranking page from the Jobs page and the existing candidate search page from the Candidates page.
11. THE Frontend SHALL NOT change the requests that the matching, job ranking and candidate search pages send, or the data they display, beyond layout, so that no new matching, scoring or search behaviour is introduced.
12. THE Frontend SHALL NOT request, from any Candidate page, a contract that returns admin notes, the one-on-one write-up or internal assessment, and every response shown to a Candidate SHALL continue to omit those three items as enforced by the backend services.

### Requirement 12: Local demo readiness

**User Story:** As a team member preparing a demo, I want one documented local setup that produces a populated system, so that I can demonstrate every Role without manual data entry.

#### Acceptance Criteria

1. THE Platform SHALL provide an `.env.example` in each of the five services that lists every setting the service reads, with one comment and one safe local value per setting, and SHALL provide a Frontend `.env.example` listing every `VITE_` setting with one comment and one safe local value per setting.
2. THE job-service `.env.example`, application-service `.env.example` and ai-matching-service `.env.example` SHALL document the local values that connect the services over HTTP, including `JOB_SOURCE_KIND=http`, `NOTES_SOURCE_KIND=http` and `REFERRAL_COUNT_SOURCE_KIND=http`, together with each internal address, shared internal key and token those values require.
3. THE Platform SHALL document in one README section the ordered steps to run the full local system (starting the database, preparing each service's environment file, migrating each service, running the demo command, starting the five services, starting the Frontend), with the local port of each of the five services and of the Frontend.
4. WHEN the operator runs the documented demo command against a local system whose services are reachable and migrated, THE Platform SHALL create the Demo_Dataset and SHALL report completion to the operator.
5. THE Demo_Dataset SHALL contain one HL_Admin account, at least one Referrer account that is approved, at least one Referrer account that awaits approval, and at least one Candidate in each of these Lifecycle_States: `Registered`, `Under_Review`, `One_on_One_Scheduled`, `Approved_Active` and `Declined`.
6. THE Demo_Dataset SHALL contain at least one open HL-posted job, at least one open referral job, at least one confirmed CV for an `Approved_Active` Candidate such that the Candidate Matches of that Candidate and the HL_Admin ranking each list at least one result, at least one application in Interested, at least one application in Submitted, and at least one thread containing at least one message from the HL_Admin and at least one message from the Candidate or Referrer participant of that thread.
7. THE Demo_Dataset SHALL use fictional names and email addresses whose domain is reserved for documentation use, and SHALL contain at least one Account name written in Arabic script and at least one written in Hebrew script.
8. THE demo command SHALL create each record of the Demo_Dataset only through the contract or command of the service that owns that record, and SHALL NOT write into the tables of another service.
9. IF the demo command runs when a required service is unreachable or not migrated, THEN THE demo command SHALL stop before creating further records, SHALL show an error naming the unavailable service and the step that fixes it, SHALL exit with a failure indication, and SHALL leave no partial record that causes a later run of the demo command to fail.
10. IF the application environment setting of a service the demo command or the removal command targets is not the local development value, THEN THE command SHALL refuse to run, SHALL show an error stating the setting and the required value, SHALL exit with a failure indication, and SHALL create, change or delete no record.
11. WHEN the Platform sends a verification email or a password-reset email while running locally, THE Platform SHALL deliver the message, including its link, to the local email sink where the operator can read it.
12. THE Platform SHALL document the Email address, the Role and the sign-in credential of each demo account, and a demo script that has at least one ordered flow each for a Candidate, an HL_Admin and a Referrer.
13. WHEN the operator runs the documented removal command, THE Platform SHALL delete every record of the Demo_Dataset and SHALL leave every record that is not part of the Demo_Dataset unchanged.
14. WHEN the operator runs the demo command a second time against a system that already holds the Demo_Dataset, THE Platform SHALL leave every existing record unchanged and SHALL create no duplicate account or record.
15. THE README SHALL state where the operator reads the local email sink and how to open the verification and password-reset links from it.
16. THE Platform SHALL contain no real secret, credential or personal data in any committed file of the demo setup, including the `.env.example` files, the README and the demo script.

### Requirement 13: Verification of the integrated product

**User Story:** As a maintainer, I want automated and manual checks that prove the integration works, so that the demo does not regress.

#### Acceptance Criteria

1. WHEN the Frontend test suite runs, THE Frontend test suite SHALL fail if, for any of the three Roles, the App_Shell shows a set of Navigation_Entries that differs from the set defined for that Role in requirement 8, or shows any Navigation_Entry defined only for another Role.
2. WHEN the Frontend test suite runs, THE Frontend test suite SHALL include at least one passing test for each success path and each failure path defined in requirements 1, 2 and 3.
3. WHEN the Frontend test suite simulates two or more concurrent requests that each receive an expired-access-credential result, THE Frontend test suite SHALL verify that exactly one renewal request is sent to Identity_Service and that every waiting request is retried once after the renewal succeeds.
4. WHEN the Frontend test suite simulates a rejected renewal, THE Frontend test suite SHALL verify that the Session ends, that stored credentials are cleared, and that the Visitor is shown the sign-in screen.
5. WHEN the Frontend test suite runs, THE Frontend test suite SHALL fail if any translation key used in Frontend source is missing from the English, Arabic or Hebrew locale file, or if any of the three locale files contains a key absent from either of the other two.
6. WHEN the Frontend test suite switches the language to Arabic or Hebrew, THE Frontend test suite SHALL verify that the document direction is right-to-left, and WHEN it switches the language to English, THE Frontend test suite SHALL verify that the document direction is left-to-right.
7. WHEN the Candidate_Service test suite runs, THE Candidate_Service test suite SHALL include at least one passing test for each of the following behaviours of requirement 6: the Lifecycle_State filter, name search, paging, stable ordering across repeated requests, and the forbidden result for a caller who is not an HL_Admin.
8. WHEN the Page_Audit check runs, THE Page_Audit check SHALL fail and SHALL name each offending route if a registered Frontend route has no Page_Audit entry, if a Page_Audit entry has no registered route, or if an audited page has neither a Navigation_Entry nor a parent page.
9. THE Platform SHALL provide a manual demo checklist that lists, for each of the three Roles, one complete journey with numbered steps, the expected result of each step, and a pass/fail field, executed against the Demo_Dataset on a clean local checkout.
10. WHERE the manual demo checklist is executed, THE manual demo checklist SHALL require each Supported_Language to be exercised on at least one page per Role, and SHALL require the result to be recorded as pass or fail with the tester name and date.
11. WHEN this feature is complete, THE Frontend SHALL pass its lint, format check, type check, test and build commands with zero errors.
12. WHEN this feature is complete, THE Platform SHALL pass the lint, format check, type check and test commands with zero errors for each backend service changed by this feature.

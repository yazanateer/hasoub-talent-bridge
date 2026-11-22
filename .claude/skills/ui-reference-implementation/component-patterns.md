# Component patterns

What exists, where new things go, and how page patterns map to
components. State as of the skill's creation; re-check the tree, it changes.

## Where things live (from `.kiro/steering/structure.md`)

| Kind | Location |
|------|----------|
| Route page | `src/pages/<Name>Page.tsx`, route in `App.tsx`, path constant in `src/lib/<domain>/paths.ts` |
| Generic presentational component (no domain types) | `src/components/<Name>.tsx` (e.g. future `layout/`, `PageHeader`) |
| Domain component | `src/components/<domain>/<Name>.tsx` (`jobs/`, `applications/`, `candidateFile/`, `threads/`, `scheduling/`, `referrers/`) |
| shadcn primitive | `src/components/ui/<name>.tsx` (generated, then lightly edited only for RTL/a11y) |
| API calls + query hooks + Zod schemas + error-key maps | `src/lib/<domain>/` |
| Strings | `src/i18n/{en,ar,he}.json` |
| Tests | `X.test.tsx` next to `X.tsx`; helpers in `src/test/` (`renderWithProviders`, fixtures) |

Conventions: function components, **named exports** (pages also
`export default` for the router), one component per file, `@/` alias,
`cn()` from `cn` for class merging.

## Existing building blocks — reuse these

| Need | Use |
|------|-----|
| Any button | `@/components/ui/button` (`Button`, `buttonVariants` for links styled as buttons) |
| User/third-party text in any language | `BidiText` (`block` for paragraphs) |
| Route protection | `RouteGuard` in `App.tsx` (do not re-implement in pages) |
| Session / role | `useSession()` from `@/lib/auth/useSession` |
| Application status | `applications/ApplicationStatusBadge` |
| Job status / source / referral | `jobs/JobStatusBadge`, `jobs/JobSourceBadge`, `jobs/ReferralAvailableBadge` |
| Referrer approval state | `referrers/ApprovalStateBadge` |
| CV state | `CvStatusBadge` |
| Score band | `BandBadge` (a label, never a verdict) |
| Note tier | `candidateFile/NoteTierBadge` |
| Job summary | `jobs/JobCard` (accepts `to` and `children` for actions) |
| Job filters | `jobs/JobFilters` (`variant="admin" | "candidate"`) |
| Timelines | `applications/ApplicationTimelineList`, `candidateFile/FileTimeline`, `jobs/StatusHistoryTable` |
| Threads | `threads/*` (`ThreadView`, `MessageList`, `ThreadReplyForm`, `ThreadEmptyState` …) |
| Dates / numbers / salary | `jobs/format.ts`, `lib/candidateFile/useFormatDateTime.ts` |
| Input class strings | `scheduling/styles.ts` (`inputClass`, `textareaClass`), `lib/threads/styles.ts` (`INPUT_CLASS`) — see duplication note |

## Known inconsistencies (fix only inside a task that touches them)

- **No app shell.** Every page renders its own `<main>` with its own width
  (`max-w-sm` … `max-w-6xl`, mostly `2xl`/`3xl`). Any shell, header or
  navigation is new work that needs a spec task.
- **Only `Button` is a shadcn primitive.** Inputs, selects, tables and
  dialogs are native elements with hand-written classes, duplicated across
  `scheduling/styles.ts`, `lib/threads/styles.ts`, `JobFilters`
  (`selectClass`) and inline in pages (e.g. `AdminApplicationsPage`).
- **Hand-rolled dialogs** (`BelowThresholdDialog`, `OverrideControl`) have
  `role="alertdialog"` but no focus trap, Escape handling or focus return.
- **Tables** are hand-written in 8 files with slightly different cell
  padding.

When a task touches one of these, converge it on the target pattern below
instead of adding a fourth variant. Do not sweep untouched files.

## Target shared components (create on first real need)

Create these only when a task needs one **and** the pattern is (or will be,
per the spec) used on ≥ 2 pages. Generic components take content via props
and children, carry no domain types, fetch nothing, and know nothing about
roles.

| Component | Page pattern | Responsibility |
|-----------|-----------|----------------|
| `layout/AppShell` + `layout/AppHeader` | all (top bar) | top bar, nav from a role-provided item list, `<main>` container. Role → items mapping lives in one module built from the existing `lib/<domain>/paths.ts` constants (e.g. a new `lib/navigation/items.ts`), not in the shell; `lib/auth/navigation.ts` is the axios redirect bridge, leave it alone |
| `layout/PageContainer` | all | `mx-auto w-full px-4 md:px-6 py-6 md:py-8` with a `width: "narrow" | "form" | "wide"` prop → `max-w-2xl | 3xl | 6xl` |
| `PageHeader` | List, Detail, Single-task form | back link, `h1`, subtitle, meta slot, actions slot |
| `Panel` (or shadcn `Card`) | Detail, Multi-field form, Guidance | bordered surface with optional icon + title |
| `QueryState` | — (derived) | renders loading / error (with retry) / empty / children from a TanStack Query result plus i18n keys; does not own the query |
| `KeyValueList` | Detail (aside key–value card) | `<dl>` with muted `<dt>` above `<dd>` |
| `Callout` | Guidance (warning callout) | `role="note"` tinted panel with icon and lead text |
| `FilterField` / filter column | List | label + select pair; replaces the duplicated select styling |
| `ResultCount` | List | localized plural count |
| `SegmentedTabs` | List (view tabs with counts) | radio-group semantics or shadcn `Tabs`, with counts |
| `Dropzone` | Single-task / Multi-field form | wraps `<input type="file">`; upload logic stays in `CvUploadControl` / CV hooks |

Domain components keep business decisions (what status means, what a role
may do, which fields exist). Generic components only lay things out.

## Role variants: one component, not three

Candidate, Referrer and HL Admin screens often show the same object
(a job, a thread, an application). Rules:
- Share the presentational component; vary by props or slots
  (e.g. `JobCard` + `children` for role-specific actions,
  `JobFilters variant`).
- Role-specific **data** differences come from separate API schemas
  already (e.g. admin vs self candidate file). Never take a wider schema and
  hide fields in the UI.
- Do not branch on `session.role` inside a shared presentational
  component. The page (already behind `RouteGuard`) decides which actions to
  pass in.
- If two role pages differ only in actions, extract the shared body; if
  they differ in data and flow, keep separate pages.

## Adding a shadcn primitive

1. Use the project's CLI from `frontend/`: `npx shadcn@latest add <name>`.
   `components.json` already sets `style: base-nova`, `rtl: true`, lucide
   icons and the `@/components/ui` alias.
2. Before accepting: if the command wants to install a **new npm package**
   (beyond `@base-ui/react`, `class-variance-authority`, `lucide-react`,
   `cn`, `tw-animate-css`, which exist), stop. `AGENTS.md` allows a new
   dependency only when the feature's `design.md` names it.
3. Review the generated file for physical direction classes
   (`left-`/`right-`/`ml-`/`pr-` …) and replace them with logical ones.
4. Keep the primitive generic; no i18n inside `ui/` except via props.
5. Primitives that will be wanted first: `input`, `textarea`, `label`,
   `select` (or keep native `<select>` styled once), `dialog`,
   `alert-dialog`, `table`, `card`, `badge`, `tabs`, `accordion`, `sheet`,
   `skeleton`.

## Forms

- Schema in `src/lib/<domain>/schemas.ts` (Zod v4), resolver via
  `@hookform/resolvers/zod`, `useForm` in the form component.
- Error messages are i18n keys; map server error codes through the
  domain's `errors.ts`.
- Submission goes through the domain's mutation hook; disable submit while
  pending; keep the form's existing payload shape.

## Data

- Read: the domain `useX` hook. Never `useQuery` with an inline `axios` call
  in a component.
- Write: the domain mutation hook; invalidate through the hook's existing
  keys.
- Do not change query keys, polling intervals (`threads/config.ts`), or
  page sizes while restyling.

## Tests to keep green / add

- Existing `data-testid`s are test contracts; keep them on the same
  semantic element when restructuring markup.
- New shared components get a small test (renders, a11y role, RTL-safe
  where relevant). See `pages/applications.rtl.test.tsx` and
  `i18n/locales.test.ts` for the RTL and locale-parity patterns.

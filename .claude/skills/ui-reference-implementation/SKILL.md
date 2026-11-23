---
name: ui-reference-implementation
description: Implement or review Hasoub Talent Bridge frontend UI against the project's defined page patterns and visual principles. Use whenever a task builds, restyles or reviews a page, layout or shared component in frontend/, so the result stays consistent, restrained, RTL-safe and does not touch business logic.
argument-hint: "[page, component or route to work on]"
---

Target: `$ARGUMENTS` (a page, component or route; empty means "the UI work in
the current task").

This skill governs **how** UI is built. It does not replace the spec workflow
in `AGENTS.md`: UI code is still written only inside an approved
`tasks.md` task (`/spec-execute`) or as a genuinely small fix. A visual
overhaul, a new app shell, or a change to brand tokens needs its own spec.

Files in this skill:

| File | Read when |
|------|-----------|
| `visual-principles.md` | always, before writing markup or classes |
| `component-patterns.md` | before creating or changing any component |
| `review-checklist.md` | after every UI change, before reporting done |

## Page patterns

Every in-app screen follows one of these patterns. Their exact layout,
widths, spacing and controls are in `visual-principles.md`.

| Pattern | Contents | Use it for |
|---------|----------|-----------|
| **List** | top nav with active item, page header, optional segmented tabs with counts, search (+ grid/list toggle where both views exist), filter column, result count, card grid or table with tag/status badges | any list / browse / search / queue page |
| **Detail** | back link, tag row, title + meta row, ID line, external link, main content panel, aside with one primary-action card and a key–value info card | any detail / record page |
| **Single-task form** | narrow page, upload dropzone, labelled divider, textarea, inline label+select row, one primary button | upload / one-step actions |
| **Multi-field form** | form card with icon title, two-column field grid, required `*` and "(optional)" markers | create / edit forms |
| **Guidance** | inline selector bar, warning callout, tinted info panel, action panel with trailing button, accordion | help / guidance / info pages |

Marketing-page styling (hero, gradients, glows, stats rows) is never used
inside the authenticated app. Do not copy branding, logos, product names or
copy from any other product.

## Workflow (do these in order)

1. **Pick the pattern.** Choose the page pattern above that matches the
   page and read its sections in `visual-principles.md`. Name the pattern
   you are following (e.g. "List pattern").
2. **Inspect the current code.** Read the page in `frontend/src/pages/`, the
   components it uses, and its query hooks in `frontend/src/lib/<domain>/`.
   Note what data it fetches, which states it renders, and its tests.
3. **Find reusable components.** Check `frontend/src/components/` and
   `component-patterns.md` for an existing component before writing one.
4. **Find shadcn primitives.** Check `frontend/src/components/ui/`. Only
   `button.tsx` exists today. If a primitive is needed (Dialog, Input,
   Select, Table, Badge, Card, Tabs, Accordion…), see
   `component-patterns.md` → "Adding a shadcn primitive".
5. **Compare.** List the concrete differences between the current UI and the
   pattern (spacing, hierarchy, widths, states, controls). Write the list
   in your reply before editing.
6. **Make the smallest coherent change** that closes those differences.
   Presentation only: markup, classes, layout, extraction of a presentational
   component. No redesigns, no reordering of a flow, no new features.
7. **Preserve behaviour.** Same queries, mutations, query keys, form schemas,
   route paths, guards, `data-testid`s and props contracts. Existing tests
   must pass without being weakened.
8. **Run `review-checklist.md`** and report against it.

If the pattern and the approved spec disagree, the spec wins; say so.
If no pattern covers what you need, follow
`visual-principles.md` and say the result is derived.

## Non-negotiable rules

### Stack
React 19, Vite, TypeScript strict, Tailwind CSS v4 (CSS-first, tokens in
`src/index.css`), shadcn/ui (`base-nova` style on `@base-ui/react`, RTL
enabled in `components.json`), React Router, TanStack Query + axios,
React Hook Form + Zod, react-i18next, lucide-react icons. Do not add another
component library, icon set, CSS framework, CSS-in-JS, or animation library.

### Implementation safety
- Do not modify backend contracts, schemas or services to simplify the UI.
- Do not change API behaviour unless the approved spec requires it.
- Do not remove or hide working features, controls, links or states.
- Do not introduce mock, sample or placeholder data into production code
  paths. Fixtures stay in `src/test/`.
- Do not bypass the TanStack Query hooks in `src/lib/<domain>/` or call axios
  directly from a component. Server state stays in Query.
- Do not bypass React Hook Form + Zod for forms that already use them; new
  forms use them too.
- Do not break or reorder route guards (`RouteGuard` in `App.tsx`).
- Do not hard-code role behaviour; read the role from `useSession()`.
  `RouteGuard` is a usability aid; the backend enforces access.
- Never render data a role must not see (PRD invariants: admin notes,
  one-on-one write-up and internal assessment never reach the candidate UI).
- Scores are bands and sort order, never a gate: do not style a band as
  pass/fail or disable an action because of it.
- Do not break RTL (see below).

### Localization and RTL
- Every user-facing string, including `aria-label`, `title`, `placeholder`,
  `alt` and empty/error text, goes through `t('scope.key')`, with keys added
  to `en.json`, `ar.json` and `he.json` in the same change. No hard-coded
  display strings, ever.
- Direction comes from `<html dir>` (set by `src/i18n/index.ts`). Do not set
  `dir` on layout containers.
- Use logical utilities only: `ms-/me-`, `ps-/pe-`, `start-/end-`,
  `text-start/text-end`, `border-s/border-e`, `rounded-s/rounded-e`. Never
  `ml-/mr-/pl-/pr-/left-/right-/text-left/text-right` for layout.
- Directional icons (arrows, chevrons for "back"/"next", external-link
  arrows) flip in RTL: add `rtl:-scale-x-100`. Non-directional icons do not.
- User-entered or third-party text (names, job titles, company names,
  thread messages, CV text) renders through `BidiText` (or `dir="auto"`),
  so mixed Arabic/Hebrew/English lays out correctly.
- IDs, URLs, emails, numbers with units and salary ranges render `dir="ltr"`
  inside their container, as the existing code does.
- Dates and numbers use the existing `Intl`-based formatters
  (`components/jobs/format.ts`, `lib/candidateFile/useFormatDateTime.ts`).

### Accessibility
- Semantic landmarks: one `<header>`, `<nav aria-label>`, one `<main>`, one
  `<h1>` per page, headings in order, `<section aria-labelledby>` for panels.
- Every control is reachable and operable by keyboard; tab order follows
  visual order in both directions.
- Visible focus on every interactive element (`focus-visible:ring-3
  focus-visible:ring-ring/50`, as `Button` does). Never `outline-none`
  without a replacement.
- Every input has a `<label htmlFor>`; required fields use `aria-required`;
  errors are linked with `aria-describedby`, set `aria-invalid`, and the
  form summary uses `role="alert"`.
- Dialogs trap focus, close on Escape, restore focus, and are labelled.
- Loading uses `role="status"`; errors use `role="alert"`.
- Meaning never depends on colour alone: a status always has a text label,
  and preferably an icon (see `ApplicationStatusBadge`).
- Text contrast at least WCAG AA (4.5:1 body, 3:1 large text and UI
  boundaries). Muted text and any accent-on-white text must be checked,
  not assumed.

### Responsive
Follow the patterns closely at desktop (≥ 1024 px). Below that, keep every
function and the information order; restructure rather than shrink. Concrete
breakpoints are in `visual-principles.md` → "Responsive behaviour".

## Reporting

End with: files changed; which page pattern was followed; the
differences closed; anything derived rather than referenced; and the
`review-checklist.md` results with the actual command output for any
failing check.

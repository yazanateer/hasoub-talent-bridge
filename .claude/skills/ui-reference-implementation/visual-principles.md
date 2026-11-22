# Visual principles

These are the target patterns for the authenticated app, described in text
and rounded to the Tailwind scale. The five page patterns (List, Detail,
Single-task form, Multi-field form, Guidance) are defined in `SKILL.md`.
Values marked **(derived)** follow from the principles rather than from a
named page pattern.

## Character

Professional, structured, information-dense but readable, restrained.
Every visual element must carry information or affordance. One accent colour,
used for the single most important action or link on a screen. Neutral
surfaces, thin borders, minimal shadow.

**Never inside the app:** gradients, glows, blurred colour blobs, grid
backgrounds, gradient borders, marquees, "LIVE" tickers, oversized hero type,
big vanity-stat rows, decorative icons with no meaning, entrance animations,
hover lifts. These belong, at most, to a public marketing page and only if a
spec asks for one.

## Colour

Use semantic tokens from `src/index.css` only. No hex, `rgb()`, `oklch()` or
Tailwind palette colours (`bg-orange-500`, `text-green-600`…) in components.

| Role | Token to use | Notes |
|-------------------|--------------|-------|
| Page background (very light grey) | `bg-muted/40` on the app body **(derived until tokens land)** | cards sit on it in white |
| Card / panel / header surface | `bg-card`, `bg-background` | |
| Primary text (near-black navy) | `text-foreground` | |
| Secondary text (slate grey) | `text-muted-foreground` | subtitles, meta, labels in key–value lists |
| Borders (hairline grey) | `border` / `border-border` | 1 px everywhere |
| Dark filled button (navy) | `Button` `variant="default"` (`bg-primary`) | header CTA, "Start practice" |
| Orange primary action / links | **accent token, not yet defined** | see "Brand tokens" |
| Destructive | `text-destructive`, `Button variant="destructive"` | |

### Brand tokens (pending a spec)
The target look is a dark slate-navy primary and a warm orange accent. The
current theme is shadcn's neutral default, and changing tokens is an
app-wide visual change, so it needs an approved spec (e.g. a UI-foundation
spec). Until then:
- keep using `primary` (near-black) where the target uses navy;
- do **not** introduce orange ad hoc; use `primary` for the main action and
  `text-primary underline-offset-4 hover:underline` for links;
- when the spec lands, the orange is added as a token pair
  (e.g. `--brand` / `--brand-foreground`, registered in `@theme inline`) and
  used through `bg-brand`, `text-brand`. Orange text on white must meet AA
  (a light orange on white usually does not; darken it).
- Do not reproduce any third-party brand palette exactly.

### Status colour
Status tones are soft tinted backgrounds with a text label (e.g. an "open"
badge: light green fill, green text). Use the existing tone maps in
the domain badges (`ApplicationStatusBadge`, `JobStatusBadge`, …). A new
success/warning tone is a token addition (spec), not a palette class.

## Typography

Font family is set in `index.css`. Geist has no Arabic or Hebrew glyphs;
the font that covers all three scripts is a spec decision (`tech.md`). Do
not swap fonts inside a feature task.

| Element | Target | Classes |
|---------|-----------|---------|
| Page title (`h1`) | ~30–36 px, bold, tight | `text-2xl md:text-3xl font-semibold tracking-tight` |
| Page subtitle | ~18 px, muted, one line | `text-base text-muted-foreground` |
| Panel title (`h2`) | ~20 px, semibold | `text-lg font-semibold` |
| Card title (in a list) | ~17 px, semibold | `text-base font-semibold` |
| Body | ~15–16 px | `text-sm` in dense admin views, `text-base` in reading areas (job description) |
| Meta / IDs / helper text | ~13–14 px, muted | `text-sm text-muted-foreground`; IDs `text-xs` + `dir="ltr"` |
| Field label | ~15 px, medium, above field | `text-sm font-medium` |
| Section divider label | small caps, tracked, muted | `text-xs uppercase tracking-wide text-muted-foreground` (Latin only; uppercase has no effect in AR/HE, which is fine) |

Rules: max two weights per screen (regular + semibold; bold only for `h1`
if needed). Body line length ≤ ~75 characters (`max-w-prose` on long text).
Numbers in tables use `tabular-nums`.

## Spacing and width

- Base rhythm: 4 px. Use only Tailwind steps 1, 1.5, 2, 3, 4, 6, 8, 10, 12.
- Page container: `mx-auto w-full max-w-6xl px-4 md:px-6`
  (content width ≈ 1140 px).
- Narrow single-task pages (upload, single form, guide):
  `max-w-2xl` (≈ 660 px); multi-field form card: `max-w-3xl`.
- Vertical page padding: `py-6 md:py-8`.
- Header block → first content: `gap-6`. Between stacked panels: `gap-4`
  to `gap-6`. Inside a card: `p-4 md:p-6`, internal `gap-3`/`gap-4`.
- Field label → control: `gap-1.5`. Field → field: `gap-4`. Form grid:
  `grid gap-4 md:grid-cols-2`.
- Detail layout: `grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]`
  (main ≈ 2/3, aside ≈ 1/3).
- List layout with filter column:
  `grid gap-6 lg:grid-cols-[14rem_minmax(0,1fr)]`.

## Surfaces

- Card / panel: `rounded-lg border bg-card` + optional `shadow-xs`. No
  `shadow-md` or larger in the app. Radius stays at the theme's `lg`
  (10 px); never `rounded-2xl`/`3xl` on content cards.
- Emphasised action card (e.g. the "apply / request referral" card): same card
  with an accent border (`border-primary/30` until the brand token exists).
  At most one emphasised card per screen.
- Tinted info panel / callout (e.g. a disclaimer): `rounded-lg border
  bg-muted p-4` with a leading icon and a bold lead word, `role="note"`;
  warning tone only via a token.
- Divider with centred label (e.g. "or paste CV text"): flex row of
  two `h-px flex-1 bg-border` with the label between, logical gaps.
- Accordion rows: full-width button rows separated by `border-b`, chevron
  at the end, `aria-expanded`.
- Dropzone: `rounded-lg border-2 border-dashed p-6`, icon + title + accepted
  types; it must wrap a real `<input type="file">` with a visible label and
  keyboard activation.

## Application shell

Target: a **top bar**, not a sidebar.
- Header: `sticky top-0 z-40 h-14 border-b bg-background`; inner container
  identical to the page container so the logo aligns with page titles.
- Start: product mark + name ("Hasoub Talent Bridge" via i18n; no copied
  logo). End: primary nav, then account control.
- Nav items: icon (`size-4`) + label, `h-9 rounded-md px-3 text-sm`,
  inactive `text-muted-foreground hover:bg-muted hover:text-foreground`,
  active `bg-muted text-foreground font-medium` with `aria-current="page"`
  (use `NavLink`). Active state must not rely on colour alone: the filled
  background plus `aria-current` carry it.
- Nav items come from the session role (Candidate / Referrer / HL Admin),
  each role seeing only its own routes. No marketing links in the app nav.
- Language switch and sign-out live in the account area, not the main nav.
- **Sidebar (derived):** if a spec adds a side
  navigation for the admin area because the item count outgrows the top bar,
  use shadcn `Sidebar` with the existing `--sidebar-*` tokens, grouped by
  domain (Candidates, Jobs, Applications, Referrers, Threads), same active
  treatment as the top bar, collapsible to icons ≥ md and a sheet < md. Do
  not add one without a spec.

## Page header

Order: optional back link → optional tag row → `h1` → subtitle/meta →
page-level actions.
- Back link (e.g. "← Back to jobs"): `text-sm text-muted-foreground`
  with a flipped arrow, above the title. Use it on detail pages instead of
  breadcrumbs; breadcrumbs only when hierarchy is ≥ 3 levels **(derived)**.
- Title and actions share a row: `flex flex-wrap items-start
  justify-between gap-4`; actions wrap under the title on small screens.
- Meta row (e.g. location / level / posted / type): icon + text pairs,
  `flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground`.

## Lists and tables

- Browsing lists (jobs for candidates/referrers): card grid (List pattern),
  `grid gap-4 md:grid-cols-2`, each card = tag row → title link → meta row
  → 2-line clamped excerpt (`line-clamp-2`) → one secondary link.
- Admin operational lists (applications, review queue, deletion requests,
  audit log): **tables (derived)**. Dense rows:
  `text-sm`, cells `px-3 py-2`, header `text-start font-medium
  text-muted-foreground border-b`, rows `border-b`, hover `bg-muted/50`,
  `tabular-nums` for numbers/dates. Wrap in `overflow-x-auto` inside a card.
  First column is the record's link. Row actions at the end, as buttons.
- Result count above the list: `text-sm text-muted-foreground`
  (e.g. "24 jobs found"), localized with plural keys.
- Pagination follows the existing "Load more" infinite-query pattern; do
  not switch to numbered pages without a spec.

## Filters and search

- Search: full-width input with a leading search icon, `h-10`, placeholder
  via i18n, `type="search"`, a real label (visually hidden is fine).
- Filter column (List pattern): a `Filters` heading, then stacked
  label-above-select pairs, `h-9` selects. Below `lg` it collapses into a
  "Filters" button that opens a sheet, with an applied-count.
- Segmented tabs with counts: `rounded-lg border
  p-1`, items `rounded-md px-3 h-8 text-sm`, active `bg-muted`, counts
  `text-muted-foreground tabular-nums`. Use for ≤ 7 mutually exclusive
  views; it scrolls horizontally on small screens rather than wrapping.
- Grid/list toggle: icon buttons with `aria-label` and `aria-pressed`.
  Only where both views exist.
- Filters only narrow what the server already scopes (existing rule in
  `JobFilters`).

## Forms

- Label above control; required marker `*` with an i18n'd
  screen-reader text; optional fields show "(optional)" muted after the
  label.
- Controls `h-9` (inputs/selects), textareas `min-h-32`, full width within
  their grid cell.
- Inline compact form row (end of a Single-task form): label + select pairs in
  a `flex flex-wrap items-center gap-3` row with the submit at the end,
  stacking on small screens.
- Primary submit: one per form, at the end. Disabled state uses the
  primitive's `disabled:opacity-50`; explain why it is disabled in helper
  text when not obvious.
- Validation messages under the field in `text-sm text-destructive`,
  linked by `aria-describedby`.

## Buttons

- Primary: `Button` default. One per view region.
- Secondary: `variant="outline"`; full-width stacked secondaries are fine
  inside an aside action card (e.g. "Analyze my CV", "Save job").
- Tertiary/navigation: `variant="ghost"` or `variant="link"`.
- Icon + label: icon first in reading order (`data-icon="inline-start"`).
  Icon-only buttons need `aria-label`.
- Sizes: `default` (h-8) in dense admin UI, `lg` (h-9) for page-level
  primary actions. Full-width (`w-full`) only inside narrow cards/asides.

## Badges / tags

- Neutral tags (company, category, work mode): `rounded-full border
  px-2.5 py-0.5 text-xs font-medium`, `bg-muted` or outline.
- Status badges: the existing domain badges; label + icon + tone, never
  colour only. Status tags read as small tinted pills, not saturated chips.
- Keep badges to one row; overflow wraps, never truncates the status.

## States

Every data-driven region renders all four states, in place, at the size of
the content it replaces (no layout jump):
- **Loading:** skeleton blocks shaped like the content (`animate-pulse
  rounded-md bg-muted`) or the existing `role="status"` text. No spinners
  that cover the page.
- **Empty:** short i18n sentence in `text-muted-foreground`, plus the one
  next action if one exists (e.g. "Post a job"). No illustrations.
- **Error:** `role="alert"`, `text-destructive`, the mapped i18n error
  key from `lib/<domain>/errors.ts`, and a retry button where the query
  can be refetched.
- **Forbidden/not available:** the existing domain messages (e.g.
  `browsing_not_available`) in a bordered panel.

## Dialogs

shadcn `Dialog` / `AlertDialog` (focus trap, Escape, focus return,
`aria-labelledby`/`describedby`). `max-w-md`, `p-6`, title `text-lg
font-semibold`, actions at the end: cancel `outline`, confirm `default` or
`destructive`. Confirmations that are logged (e.g. below-threshold
override) keep their exact wording keys.

## Motion

Only functional transitions: colour/opacity on hover and focus (≤ 150 ms),
accordion/sheet open-close from the primitives. Respect
`motion-reduce:` and never animate layout on load.

## Responsive behaviour

| Width | Behaviour |
|-------|-----------|
| Desktop ≥ 1024 (`lg`) | Full target layout: top nav inline, filter column beside results, two-column detail with aside, two-column card grid, two-column form grid. |
| Tablet 768–1023 (`md`) | Nav collapses to a menu button + sheet if items no longer fit; filters move behind a "Filters" sheet button; detail aside moves **below** the title block but **above** the long description so the primary action stays near the top; card grid stays 2 columns; form grid stays 2 columns. |
| Mobile < 768 | Single column. Header: mark + menu button. Primary action of a detail page is reachable without scrolling past the description (place the action card right after the header). Tables either scroll horizontally inside their card with the first column readable, or switch to stacked row cards with label–value pairs; choose one per table and keep all columns' data. Segmented tabs scroll horizontally. Touch targets ≥ 40 px. |

Test both directions at each width: RTL mirrors the order of columns
(filter column on the right in AR/HE).

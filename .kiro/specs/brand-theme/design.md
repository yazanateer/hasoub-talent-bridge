# Design Document

**Status:** approved (2026-11-26)

## Overview

This feature recolours the Frontend to the Hasoub palette, gives Latin headings a
display typeface, adds a flat brand band to each Role's home page and makes the header
mark and favicon ready for the official Hasoub mark. It changes appearance only. It adds
no route, API call, state or domain behaviour, and it touches no backend service.

The Frontend is already token-driven. Colours are CSS custom properties in
`frontend/src/index.css`, mapped to Tailwind utilities (`bg-brand`, `text-muted-foreground`
and so on), and every component reads them through those utilities. A scan of `src`
finds no colour literal outside `index.css`. So most of this work is changing token values
and proving the contrast tests still hold. Two small components change (`BrandMark`,
the home pages) and one is added (`BrandBand`).

This design was checked against the code before it was written. The candidate token values
below were applied to `index.css`, the full Frontend suite ran (58 files, 391 tests) and
the contrast test passed (23 tests); the change was then reverted. The numbers in this
document are measured, not estimated.

### Findings that changed the requirements

Three gaps were found and `requirements.md` was amended; none was changed silently.

1. **Two level-one headings.** Requirement 5.1 said the Brand_Band holds the product name
   "as the page's level-one heading". Each home page already renders its own heading
   through `PageHeader`, and requirement 5.5 allows exactly one. The band now carries the
   name as plain text, and `PageHeader` keeps the heading (5.1 reworded, Brand_Band
   glossary entry reworded).
2. **The tagline already exists.** `app.tagline` has entries in English, Arabic and Hebrew
   and is used by the public landing page. No new key is needed (5.6 and 6.1 reworded,
   Open Question 4 reworded).
3. **The current favicon is a third-party logo.** `public/favicon.svg` is the Vite logo,
   which requirement 4.5 forbids. Requirement 4.4 ("keep the current favicon") would have
   kept it. It now says "a generic favicon that is not the logo of any third-party
   product".

### Amendment 1: a positive tone (2026-11-26)

The design above was approved on 2026-11-25. After tasks 1.1 and 1.2 merged, Yazan's demo
walkthrough was compared screen by screen with the same screens on `main`. The comparison
showed a problem the token change alone created: thirteen status values use the accent
tone, so good outcomes (Approved, Confirmed, Hired, Recommended, Open) now appear in a soft
coral tint that reads as a warning. In the old orange they read as warm.

This amendment adds one semantic colour, Positive (a calm green), used only for status
values that mean a good outcome or something live. Coral stays the single accent for
actions and for states where something is in motion. It is a state colour like
`--destructive`, not a second accent, so requirement 1.4 and 9.19 of the 10a spec still
hold. `requirements.md` does not change. `STATUS_STYLES` changes after all (see "Status
tone map"), and `tasks.md` needs one appended task for it once this amendment is approved.

The second finding of the comparison, a coral "Edit" link beside a destructive "Close"
button on referral jobs, is not changed here. The two differ in lightness by 0.10, carry
different labels, and Close asks for confirmation. If HL still finds them too alike, links
can move to navy later without touching tokens.

## Architecture

```
index.css (Token_File)
 ├─ palette tokens ──────────► Tailwind utilities ──► every component (unchanged)
 ├─ display-face token ──────► base rule on h1, h2, h3 (English only)
 └─ font import (Heading_Face)

BrandMark.tsx ── header of AppShell and PublicLayout (unchanged call sites)
BrandBand.tsx ── new; mounted by AdminPage and RoleHomePage only
public/favicon.svg ── replaced
static.test.ts ── Contrast_Test extended; literal scan added
```

Nothing is added to the router, the API layer or i18n. The public landing page
(`HomePage`) keeps its existing hero, which already carries the name and the tagline on
the primary colour; it changes only through the tokens (the primary colour becomes the
brand navy). It is not a Role's home page, so it gets no Brand_Band.

## Components and Interfaces

### Token_File (`frontend/src/index.css`)

Values change in `:root`. The `.dark` block is left as it is and stays unused (Out of
Scope). Token names do not change, so no component needs an edit for colour.

### Heading_Face

- **Face:** Montserrat, variable weight axis, from `@fontsource-variable/montserrat`
  (`^5.3.0`, OFL-1.1). It is the same package family and licence as the three Noto packages
  already in use, so it is bundled and served by the application (3.2, 3.3) and no run-time
  request goes to a third party. The site's own face (Lulo Clean One Bold) is not
  available to the project; Open Question 2 decides whether it replaces this.
- **Import:** the weight-axis stylesheet only. The package ships per-script
  `unicode-range` subsets, so the browser downloads only the subsets a page uses.
- **Where it applies:** a display-face token, set to the Montserrat stack for English and
  to the existing body stack for Arabic and Hebrew. A base rule applies it to `h1`, `h2`
  and `h3`, and `BrandMark` applies it to the product name. Selecting by the document
  language (the app already sets `lang` and `dir` on `<html>`) keeps Arabic and Hebrew
  headings in their own faces (3.4).
- **No case transform and no added letter spacing for any language.** The site uses wide
  capitals; the Platform keeps sentence case because every heading is a translated string,
  and uppercase or wide tracking would change meaning and legibility in Arabic and Hebrew.
  Existing `tracking-tight` on page titles stays.
- **Fallback:** the stack ends with the body face and `system-ui`, so a failed font load
  shows headings in the body face (3.6). Montserrat is wider than Noto Sans; headings
  already wrap inside `min-w-0` flex containers, and the screenshot check in requirement 7
  looks for overflow.

### BrandMark (`components/layout/BrandMark.tsx`)

Public interface unchanged: `{ to: string }`. It renders the mark, then the product name
from `app.title`, inside the same link. The mark element is a decorative image with an
empty text alternative, because the product name is adjacent (4.1).

- **Now (Brand_Mark not supplied, requirement 4.4):** the current generic icon in a navy
  square stays. The favicon is replaced by a neutral navy square carrying the same glyph,
  drawn for this project, so the tab shows no third-party logo.
- **When HL supplies the file (Open Question 1):** the icon element is replaced by the
  supplied SVG as a static asset, and `favicon.svg` is rebuilt from it. This is one task,
  independent of the rest. The mark is never redrawn or approximated (4.2).
- **Right-to-left:** the link is a flex row, so the mark sits at the start edge and
  mirrors automatically (4.6). If the supplied mark is directional, it is not flipped; only
  its position mirrors.
- **Load failure (4.7):** the image hides itself on error; the name text is always
  rendered.

### BrandBand (`components/layout/BrandBand.tsx`, new)

```ts
// Props: none. Reads app.title and app.tagline.
export function BrandBand(): JSX.Element;
```

A full-width block with the brand background and brand foreground tokens, containing two
paragraphs: the product name (display face, large) and the tagline. It has no heading
element, no image, gradient, texture or animation (5.2) and is not a landmark.

- **Mounted by:** `AdminPage` (HL_Admin home) and `RoleHomePage` (Candidate and Referrer
  home), as the first element above the page's `Page` wrapper. On `RoleHomePage` it is
  rendered only in the main view, not in the loading, error or redirect branches; those
  states have no page content to introduce.
- **Not mounted anywhere else (5.4)** and never inside `PageHeader`, which keeps the one
  level-one heading (5.5).
- **Colour:** background `--brand`, text `--brand-foreground`: 5.87:1 (5.3). The exact site
  coral is not used anywhere in this slice, so no `Coral_Surface` token is added.
- **Narrow viewport (5.7):** text is centred, wraps, uses the page gutter (`px-4`), and no
  fixed width is set.
- **Tagline fallback (5.8):** the translation layer already falls back to English for a
  missing key (10.12 of the 10a spec); the band adds no logic.

### Favicon

`frontend/public/favicon.svg` is replaced as described under BrandMark. No change to
`index.html`.

### Components that need no edit

`Button`, `StatusBadge`, `SideNav`, link components and every page read tokens through
utilities and are recoloured by the token change.

### Status tone map (`lib/status/statusStyles.ts`, amendment 1)

`Tone` gains a fourth value, `positive`, next to `neutral`, `accent` and `danger`. Its
classes mirror the accent's four emphases with the positive tokens:

| Emphasis | Classes                                                       |
| -------- | ------------------------------------------------------------- |
| solid    | `bg-positive text-positive-foreground`                        |
| soft     | `bg-positive-soft text-positive-soft-foreground`              |
| outline  | `border-positive bg-card text-positive-soft-foreground`       |
| dashed   | `border-dashed border-positive text-positive-soft-foreground` |

Eight values move from `accent` to `positive`, keeping their emphasis and icon:

| Kind        | Value       | Emphasis |
| ----------- | ----------- | -------- |
| lifecycle   | Placed      | solid    |
| job         | Open        | soft     |
| application | Offer       | soft     |
| application | Hired       | solid    |
| referrer    | Approved    | soft     |
| meeting     | Confirmed   | soft     |
| cv          | Confirmed   | soft     |
| band        | Recommended | soft     |

Five values stay `accent` because something is still in motion and may need the user:
Under_Review, One_on_One_Scheduled, Submitted, Interviewing and the CV's Parsed (waiting
for the candidate to review it). Every other value is unchanged. Within each kind the
(tone, emphasis, icon) triples stay unique, so every badge stays distinct and carries text
and an icon (2.5; 9.6 and 10.10 of the 10a spec). No label, icon or translation changes.

## Data Models

There is no data. The Brand_Palette is the only model.

### Palette tokens (`:root`)

Hex is given for reading; the file stores `oklch()` as it does today.

| Token                                                       | Value (oklch)     | Hex       | Role                                            |
| ----------------------------------------------------------- | ----------------- | --------- | ----------------------------------------------- |
| `--background`                                              | 0.972 0.003 247.9 | `#F4F6F8` | page background                                 |
| `--card`, `--popover`                                       | unchanged (white) | `#FFFFFF` | panels                                          |
| `--foreground`, `--card-foreground`, `--popover-foreground` | 0.278 0.069 252.9 | `#0B2949` | Navy text                                       |
| `--primary` (+ sidebar primary)                             | 0.278 0.069 252.9 | `#0B2949` | default button, solid neutral badge             |
| `--primary-foreground`                                      | unchanged (white) | `#FFFFFF` |                                                 |
| `--secondary`, `--muted`, `--accent` (+ sidebar accent)     | 0.944 0.009 247.9 | `#E8EDF2` | quiet surfaces                                  |
| `--muted-foreground`                                        | 0.495 0.045 251   | `#4F647B` | secondary text                                  |
| `--border` (+ sidebar border)                               | 0.903 0.014 248   | `#D8E0E8` |                                                 |
| `--input`                                                   | unchanged         |           | input boundary, still 3:1 or more               |
| `--brand` (Coral_Text)                                      | 0.527 0.179 21.3  | `#BC2D3A` | the single accent: buttons, links, count badges |
| `--brand-foreground`                                        | unchanged (white) |           |                                                 |
| `--brand-soft`                                              | 0.955 0.02 9.8    | `#FDEBED` | soft accent badges                              |
| `--brand-soft-foreground`                                   | 0.471 0.163 21.6  | `#A3232F` | text on the soft tint                           |
| `--ring` (+ sidebar ring)                                   | 0.527 0.179 21.3  | `#BC2D3A` | focus ring                                      |
| `--destructive`                                             | 0.426 0.15 26.4   | `#8F1D1D` | errors and destructive actions                  |
| `--positive` (new, amendment 1)                             | 0.474 0.088 163.6 | `#1F6B4E` | solid positive badges                           |
| `--positive-foreground` (new)                               | white             | `#FFFFFF` | text on solid positive                          |
| `--positive-soft` (new)                                     | 0.948 0.018 166.4 | `#E3F2EB` | soft positive badges                            |
| `--positive-soft-foreground` (new)                          | 0.426 0.078 163.9 | `#1A5C43` | text on the positive tint                       |

`--radius`, the chart tokens and the `.dark` block are unchanged. The four new tokens get
matching `--color-positive*` entries in the `@theme inline` block, so the classes above
exist as Tailwind utilities.

### Why the accent is not the site coral

The site coral `#DE3E4D` is 4.28:1 on white; the accent must be at least 4.5:1 as text
(requirement 2.1). `#BC2D3A` keeps the hue (oklch hue 21.3 against 20.4) and the chroma
family and is visibly the same colour, but darker.

### Why `--destructive` changes

Requirement 1.5 asks that destructive and accent are not confused. The old destructive
(oklch 0.505 0.213 27.5) and the new accent (0.527 0.179 21.3) differ by 0.022 in
lightness and 6 degrees in hue, which is no real difference. Destructive moves to a darker
crimson (lightness 0.426), a lightness gap of 0.10 from the accent. Colour is never the
only signal anyway: destructive actions are always a tinted button with an icon and label
behind a confirmation dialog (9.14 of the 10a spec), and danger badges carry text and an
icon. This is the one risk in the palette; Open Question 3 (match the site exactly or not)
is where HL can overrule it.

### Measured contrast

| Pair                                                        | Ratio                 | Needed |
| ----------------------------------------------------------- | --------------------- | ------ |
| Navy on background / card / muted                           | 13.58 / 14.71 / 12.49 | 4.5    |
| Muted text on background / card / muted                     | 5.63 / 6.10 / 5.18    | 4.5    |
| White on Navy (primary button)                              | 14.71                 | 4.5    |
| White on Coral_Text (brand button, Brand_Band, count badge) | 5.87                  | 4.5    |
| Coral_Text on card / background (links)                     | 5.87 / 5.42           | 4.5    |
| Soft-foreground on soft tint / on card                      | 6.44 / 7.40           | 4.5    |
| Destructive on card / background; white on destructive      | 8.89 / 8.21; 8.89     | 4.5    |
| White on Positive; Positive on card / background            | 6.42; 6.42 / 5.93     | 4.5    |
| Positive soft-foreground on its tint / card / muted         | 6.84 / 7.91 / 6.71    | 4.5    |

The brand button on the navy landing hero is 2.5:1 as a shape; its label is white on coral
at 5.87:1, so the control stays identifiable by its text. The old orange on slate had the
same property.

## Error Handling

| Condition                               | Behaviour                                                            |
| --------------------------------------- | -------------------------------------------------------------------- |
| Heading_Face does not load              | Headings fall back to the body face; layout wraps, no overflow (3.6) |
| Brand_Mark image does not load          | Image hides; product name still rendered (4.7)                       |
| Tagline key missing in a language       | English tagline shown, never the key (5.8)                           |
| A token pair falls below its threshold  | The Contrast_Test fails the build (2.1, 2.2, 2.6)                    |
| A colour literal appears in a component | The literal scan fails the build (1.2, 1.6)                          |
| Mark file not supplied                  | Generic mark and favicon stay; nothing else is blocked (4.4)         |

## Testing Strategy

All checks run in `frontend/` through the repository's lint, format, type, test and
build commands.

1. **Contrast_Test (extend `src/test/static.test.ts`).** Existing pairs now run against the
   new values. Add: coral on `muted`; coral on `brand-soft`; `brand-foreground` on brand
   at 90% opacity over the card (the button hover state, computed with the file's `over`
   helper); destructive on `muted`. Add a distinctness check that the lightness of
   `--destructive` and `--brand` differ by at least 0.08, so a later edit cannot merge
   them back (1.5). Amendment 1 adds: positive-foreground on positive, positive on card
   and on background, positive-soft-foreground on positive-soft, on card and on muted;
   and a check that the oklch hue of `--positive` is at least 90 degrees from the hue of
   `--brand` and of `--destructive`, so the green cannot drift back toward red.
2. **Colour-literal scan (new test in the same file).** Fails if any `.ts`, `.tsx` or
   `.css` file under `src`, other than `index.css`, tests and the mark assets, contains a
   hex colour, `rgb(`, `hsl(` or `oklch(` (1.2, 1.6). Tailwind named colours such as
   `text-white` are not literals and are allowed.
3. **BrandBand tests (new `BrandBand.test.tsx`).** In English, Arabic and Hebrew it shows
   the product name and the tagline, contains no heading element, and sets `lang`
   correctly through the existing i18n harness (5.1, 5.6, 5.8).
4. **Home page tests.** `AdminPage` and `RoleHomePage` render the band above their single
   `h1`; one other page (for example the jobs list) does not (5.1, 5.4, 5.5). The existing
   one-level-one-heading test in `static.test.ts` still passes because the band renders no
   `h1`.
5. **Existing suite.** Passes unchanged, apart from any test that asserts a mark or token
   value (6.3). With the candidate tokens the suite already passes with no edits.
6. **Locale parity.** Unchanged and passing; no key is added (6.1).
7. **Status tone map (amendment 1).** Extend the existing `statusStyles` test: the
   eight values listed under "Status tone map" use `positive`, the five in-motion values
   use `accent`, triples stay unique per kind, and `statusClasses` returns the positive
   classes for each emphasis.
8. **Manual evidence for the pull request (requirement 7).** Screenshots in English and in
   Arabic or Hebrew of: sign-in, the shell with each Role's home page, one table page and
   one form page, plus a narrow viewport; the measured contrast table; and which Open
   Question defaults were used. Headings in Arabic and Hebrew are checked for the body
   face and no letter spacing (3.4).

There is no backend, contract or integration test: no service is touched.

## Open Question defaults

The design is written so work can start before these are answered.

| #   | Question                 | Default used                           | If the answer differs                             |
| --- | ------------------------ | -------------------------------------- | ------------------------------------------------- |
| 1   | Official mark file       | Generic mark and favicon stay (4.4)    | One task swaps the asset and rebuilds the favicon |
| 2   | Heading face licence     | Montserrat                             | Swap the package and the one font-family token    |
| 3   | Match the site exactly   | Palette shared, text coral darkened    | Revisit `--brand` and `--destructive` together    |
| 4   | Tagline wording          | Existing strings reused                | Edit three locale values; no code                 |
| 5   | Dark mode                | Out of scope, `.dark` untouched        | Its own spec                                      |
| 6   | Positive tone (amend. 1) | Calm green `#1F6B4E` for good outcomes | Change four token values; the tone map stays      |

## Dependencies

One runtime dependency is added: `@fontsource-variable/montserrat` (OFL-1.1), allowed by
requirement 6.4. No other package changes.

## Requirements Traceability

| Requirement               | Criteria      | Covered by                                                                     |
| ------------------------- | ------------- | ------------------------------------------------------------------------------ |
| 1 Brand palette as tokens | 1.1–1.4, 1.6  | Token_File and palette table; colour-literal scan                              |
|                           | 1.5           | `--destructive` change; distinctness test                                      |
| 2 Contrast                | 2.1, 2.2, 2.4 | Measured contrast table; extended Contrast_Test                                |
|                           | 2.3           | No Coral_Surface used; the band is the accent colour with white text at 5.87:1 |
|                           | 2.5, 2.6      | Status tone map with the positive tone; Contrast_Test fails on a low pair      |
| 3 Heading face            | 3.1, 3.4      | Display-face token scoped by document language                                 |
|                           | 3.2, 3.3      | Fontsource package, bundled, OFL-1.1                                           |
|                           | 3.5           | Body faces unchanged; fallback stack per script                                |
|                           | 3.6           | Fallback stack; screenshot check                                               |
| 4 Mark and favicon        | 4.1–4.3, 4.6  | BrandMark and favicon sections                                                 |
|                           | 4.4, 4.5      | Generic mark and own favicon until the file is supplied                        |
|                           | 4.7           | Image hides on error; name is text                                             |
| 5 Brand band              | 5.1–5.5       | BrandBand, mounted by two home pages only; no heading element                  |
|                           | 5.6, 5.8      | Existing `app.tagline` with English fallback                                   |
|                           | 5.7           | Wrapping, centred, page gutter                                                 |
| 6 No behaviour change     | 6.1–6.4       | Architecture; existing suite; one dependency                                   |
| 7 Verification            | 7.1–7.5       | Testing strategy items 1–7                                                     |

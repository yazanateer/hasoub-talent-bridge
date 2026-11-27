# Implementation Plan

**Status:** approved (2026-11-25)

## Overview

Tasks follow `design.md` (approved 2026-11-25). Requirement ids are `<n>.<m>` as in
`requirements.md`. Order: tokens and their tests first (so every later change is checked
by them), then the mark and favicon, then the brand band, then verification. Every
task leaves the Frontend building and its tests passing.

Conventions for every task:

- Frontend paths are under `frontend/`. Run from `frontend/`.
- A task is done when `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build` pass for what it touched.
- Colours go through tokens only. No colour literal outside `src/index.css` and the mark and favicon assets (1.2).
- Behaviour does not change: no route, API call, query key, form schema or `data-testid` is edited (6.1). No existing test is weakened; a test is edited only when it asserts a changed token value or the mark (6.3).
- Requirements 7.2 to 7.4 (screenshots, measured contrast ratios, which Open Question defaults were used) are met in the pull request description when task 4 is done. They have no code of their own, so task 4.2 cites them.
- Task 2.3 is optional and waits for HasoubLabs to supply the official mark (Open Question 1). Nothing else depends on it.

## Tasks

- [ ] 1. Tokens, display typeface and their checks
  - [x] 1.1 Add the display typeface and scope it by language
    - Add `@fontsource-variable/montserrat` (`^5.3.0`) to `frontend/package.json`; update `package-lock.json` with `npm install`. No other dependency changes.
    - In `src/index.css` import the weight-axis stylesheet of the package; add a display-face token holding the Montserrat stack ending in the body stack and `system-ui`; set it to the body stack for Arabic and Hebrew (selected by `:lang()`); add a base rule that applies it to `h1`, `h2` and `h3`. No case transform and no added letter spacing.
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 6.4_
  - [x] 1.2 Apply the Brand_Palette tokens
    - In the `:root` block of `src/index.css` set the values in the palette table of `design.md`: background, foreground (and card, popover, sidebar foreground), primary (and sidebar primary), secondary, muted, accent (and sidebar accent), muted-foreground, border (and sidebar border), brand, brand-soft, brand-soft-foreground, ring (and sidebar ring) and destructive. Leave `.dark`, `--radius`, chart tokens, `--input` and the narrow-viewport base rule as they are.
    - Run the whole Frontend suite; it must pass with no test edits.
    - _Requirements: 1.1, 1.3, 1.4, 1.5, 2.1, 2.2, 2.3, 2.5, 6.2_
  - [x] 1.3 Extend the Contrast_Test
    - In `src/test/static.test.ts` add the text pairs: brand on muted, brand on brand-soft, brand-foreground on brand at 90% opacity over card (using the file's `over` helper), destructive on muted.
    - Add a check that the oklch lightness of `--destructive` and `--brand` differ by at least 0.08.
    - Confirm the test fails if `--brand` is set back to `#DE3E4D` (check once locally, do not commit that value).
    - _Requirements: 1.5, 2.1, 2.4, 2.6_
  - [x] 1.4 Add the colour-literal scan
    - In `src/test/static.test.ts` add a test that fails if any `.ts`, `.tsx` or `.css` file under `src`, other than `src/index.css`, test files and the mark and favicon assets, contains a hex colour, `rgb(`, `hsl(` or `oklch(`. Tailwind named colours such as `text-white` are allowed.
    - If the scan finds an existing literal, move it to a token in `src/index.css` in this task.
    - _Requirements: 1.2, 1.6_

- [ ] 2. Brand mark and favicon
  - [x] 2.1 Update BrandMark and replace the favicon
    - `src/components/layout/BrandMark.tsx`: keep the props (`{ to: string }`); render the product name in the display face; make the mark element decorative (empty text alternative) with the name adjacent; hide the image if it fails to load so the name text always shows. Keep the current generic icon in a navy square for now.
    - Replace `public/favicon.svg` with a neutral navy square carrying the same glyph, drawn for this project. It must not be the Vite logo or any third-party mark.
    - _Requirements: 3.1, 4.1, 4.3, 4.4, 4.5, 4.6, 4.7_
  - [ ] 2.2 Test BrandMark
    - New `src/components/layout/BrandMark.test.tsx`: the product name is rendered as text; the mark has an empty text alternative; after an image error event the name is still present; the link target is the `to` prop. Under `dir="rtl"` the mark precedes the name in the DOM (it mirrors by flex direction).
    - _Requirements: 4.1, 4.6, 4.7_
  - [ ]* 2.3 Use the official Brand_Mark (only when HasoubLabs supplies it)
    - Add the supplied SVG as a static asset, render it in `BrandMark` in place of the generic icon without redrawing or recolouring it, and rebuild `public/favicon.svg` from it. Update `BrandMark.test.tsx` for the asset.
    - _Requirements: 4.2, 4.3_

- [ ] 3. Brand band on each Role's home page
  - [ ] 3.1 Create BrandBand
    - New `src/components/layout/BrandBand.tsx` with no props. Two paragraphs, the product name from `app.title` in the display face and the tagline from the existing `app.tagline`, on the `--brand` background with `--brand-foreground` text. No heading element, image, gradient, texture or animation; no landmark role. Centred text that wraps, with the page gutter, no fixed width.
    - Add no translation key.
    - _Requirements: 5.1, 5.2, 5.3, 5.6, 5.7, 5.8_
  - [ ] 3.2 Mount BrandBand on the two home pages
    - `src/pages/AdminPage.tsx`: render `BrandBand` as the first element, above the `Page` wrapper.
    - `src/pages/RoleHomePage.tsx`: render it above the `Page` wrapper in the main view only, not in the loading, error or redirect branches.
    - Do not mount it on `HomePage` (public landing), any other page, or inside `PageHeader`.
    - _Requirements: 5.1, 5.4, 5.5_
  - [ ] 3.3 Test BrandBand and its placement
    - New `src/components/layout/BrandBand.test.tsx`: in English, Arabic and Hebrew it shows the product name and the tagline, contains no heading element, and shows the English tagline when the key is missing in the selected language.
    - Extend `src/pages/adminPages.test.tsx` and add a `RoleHomePage` test: the band is present above exactly one `h1` on the admin home and on the Candidate and Referrer home; one other page (for example the admin jobs page) has no band.
    - The existing one-level-one-heading scan in `static.test.ts` must still pass without edits.
    - _Requirements: 5.1, 5.4, 5.5, 5.6, 5.8_

- [ ] 4. Verification and wiring
  - [ ] 4.1 Run the full checks and fix fallout
    - Run lint, format check, typecheck, test and build. Fix any failure that comes from this feature. Check the heading wrap on narrow viewports and in the three languages with the wider display face; fix any overflow with wrapping classes, not with fixed widths.
    - Confirm `git diff` shows no change to routes, API clients, query keys, form schemas or `data-testid` values.
    - _Requirements: 6.1, 6.2, 6.3, 7.1, 7.5_
  - [ ] 4.2 Prepare the verification evidence for the pull request
    - Run the Contrast_Test and record the measured ratio of each accent token pair in the pull request description.
    - Start the app with the demo data and attach screenshots in English and in one right-to-left language of: sign-in, the shell with each Role's home page, one table page and one form page, plus one narrow-viewport screenshot.
    - State in the pull request which Open Question defaults were used (design, "Open Question defaults"). Remove any temporary file or stub left behind.
    - _Requirements: 7.2, 7.3, 7.4_

- [x] 5. Positive tone (design amendment 1, approved 2026-11-26)
  - [x] 5.1 Add the positive tokens and their contrast checks
    - In the `:root` block of `src/index.css` add `--positive`, `--positive-foreground`, `--positive-soft` and `--positive-soft-foreground` with the values in the palette table of `design.md`, and the matching `--color-positive*` entries in the `@theme inline` block. Leave `.dark` unchanged.
    - In `src/test/static.test.ts` add the pairs of Testing Strategy item 1 (amendment 1): positive-foreground on positive; positive on card and on background; positive-soft-foreground on positive-soft, on card and on muted. Add a check that the oklch hue of `--positive` is at least 90 degrees from the hue of `--brand` and of `--destructive`.
    - _Requirements: 1.1, 2.1, 2.5, 2.6_
  - [x] 5.2 Move the eight good-outcome values to the positive tone
    - `src/lib/status/statusStyles.ts`: add `positive` to `Tone` with the four emphasis classes of the "Status tone map" table; move Placed (lifecycle), Open (job), Offer and Hired (application), Approved (referrer), Confirmed (meeting), Confirmed (cv) and Recommended (band) from `accent` to `positive`, keeping each emphasis and icon. Leave the five in-motion values on `accent`. No label, icon or translation changes.
    - Extend the existing `statusStyles` test: the eight values use `positive`, the five in-motion values use `accent`, the (tone, emphasis, icon) triples stay unique per kind, and `statusClasses` returns the positive classes for each emphasis.
    - _Requirements: 2.5, 6.1, 6.3_

Task 5 runs before task 4, so the full checks and the screenshots of task 4 include it.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2"] },
    { "id": 2, "tasks": ["1.3", "2.1"] },
    { "id": 3, "tasks": ["1.4", "2.2", "3.1"] },
    { "id": 4, "tasks": ["3.2"] },
    { "id": 5, "tasks": ["3.3"] },
    { "id": 6, "tasks": ["5.1"] },
    { "id": 7, "tasks": ["5.2"] },
    { "id": 8, "tasks": ["2.3", "4.1"] },
    { "id": 9, "tasks": ["4.2"] }
  ]
}
```

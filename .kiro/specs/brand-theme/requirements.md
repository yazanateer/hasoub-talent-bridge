# Requirements Document

**Status:** approved (2026-11-25)

## Introduction

The Frontend works and is consistent, but it does not look like Hasoub. It uses a
slate-navy primary with a burnt-orange accent and a plain header with a generic icon,
while the Hasoub site (hasoub.org) uses navy, a coral red, a light grey page background,
a wide geometric heading face and the hexagon mark. A person who goes from the site to
the Platform should feel they stayed in the same place.

This feature aligns the look of the Frontend with the Hasoub brand. It changes colour
values, the heading typeface, the mark and the favicon, and adds one brand band on each
Role's home page. It adds no domain behaviour, no route, no API change and no new
translated string beyond what the band needs.

The Frontend is already token-driven: colours live as tokens in `frontend/src/index.css`,
components read them through Tailwind classes, and a test in `src/test/static.test.ts`
checks the contrast of the token pairs. So most of the work is changing token values and
proving the contrast tests still hold, not editing pages.

One finding shapes the requirements. The exact coral of the site (`#DE3E4D`) has a
contrast ratio of 4.28:1 on white, below the 4.5:1 that requirement 10.3 of
`ui-integration-and-demo-readiness` demands for normal text. It therefore cannot be the
colour of buttons or links as it is. The accent used for text and controls must be a
slightly darker coral that passes; the exact site coral may only be used where no normal
text sits on it or against it.

Owning service: the Frontend only. No backend service changes.

### Assumptions

- The official Hasoub mark and the licence for the site's heading typeface are not in
  the repository today. They have to come from HasoubLabs (Open Questions 1 and 2). Until
  they do, the Frontend keeps its current generic mark and a free typeface.
- The tokens reconciled in `ui-integration-and-demo-readiness` (design 3.5, A1) are the
  starting point. This feature amends two of its approved criteria (see "Amendments to an
  approved spec").
- Dark mode is not part of V1 UI today (the `.dark` block is unused) and stays out.

### Scope boundaries

In scope:

- The colour tokens, the heading typeface, the App_Shell mark, the favicon and the
  Brand_Band.
- Re-proving contrast, right-to-left correctness and touch targets after the change.

Out of scope: see the end of this document.

### Dependencies and sequencing

Depends on `ui-integration-and-demo-readiness` (spec 10a, done). It does not block and is
not blocked by `admin-dashboard-and-analytics` (spec 11); whichever merges second rebases
over the token values only.

## Glossary

- **Frontend**: The React single-page application in `frontend/`.
- **Role**: One of HL_Admin, Candidate, Referrer.
- **Brand_Palette**: The set of colour tokens that define the Hasoub look: Navy (text,
  primary controls, headings), Coral (the single accent), and the light grey page
  background, plus the tint and foreground tokens derived from them.
- **Coral_Text**: The coral used for text, links, buttons and any control that carries
  normal text. It passes 4.5:1 against every surface it is placed on.
- **Coral_Surface**: The exact site coral, used only for large non-text surfaces.
- **Brand_Mark**: The Hasoub hexagon mark, as supplied by HasoubLabs.
- **Brand_Band**: A flat coral band with the product name and a one-line tagline, both as
  plain text and not as a heading, placed at the top of a Role's home page.
- **Heading_Face**: The typeface used for Latin headings and the product name.
- **Token**: A named colour, radius or font value that every component reads instead of
  holding its own.
- **Token_File**: The single file in the Frontend where every Token is defined
  (`frontend/src/index.css`).
- **Contrast_Test**: The automated test that computes the contrast ratio of each
  text and control Token pair and fails below its threshold
  (`frontend/src/test/static.test.ts`).
- **Narrow_Viewport**: A viewport of 640 px or less, as in `ui-integration-and-demo-readiness`.
- **Supported_Language**: English, Arabic or Hebrew.

## Requirements

### Requirement 1: Brand palette as tokens

**User Story:** As a maintainer, I want the Hasoub colours defined once, so that the whole
Frontend can be recoloured by changing token values and nothing else.

#### Acceptance Criteria

1. THE Frontend SHALL define the Brand_Palette as Tokens in the Token_File: Navy
   as the foreground and primary colour, Coral_Text as the accent, a light grey page
   background, and the derived tint, foreground, border, ring and sidebar Tokens.
2. THE Frontend SHALL NOT contain a colour literal in any component or page, and SHALL
   contain colour literals only in the Token_File and in the Brand_Mark and favicon
   assets.
3. WHEN a Token value is changed in the Token_File, THE Frontend SHALL show the
   new colour on every control, badge, link and panel that uses that Token, with no
   per-page edit.
4. THE Frontend SHALL keep a single accent colour for interactive emphasis, as required
   by requirement 9.19 of `ui-integration-and-demo-readiness`, and SHALL use Coral_Text
   for it.
5. THE Frontend SHALL keep the destructive colour distinct from the accent, so that an
   error or destructive action is never shown in the accent colour alone.
6. IF a component needs a colour that no Token provides, THEN THE Frontend SHALL add a
   Token for it in the Token_File and SHALL NOT use a colour literal in the component.

### Requirement 2: Contrast of the new palette

**User Story:** As a user with low vision, I want the branded colours to stay readable, so
that the new look does not cost me legibility.

#### Acceptance Criteria

1. THE Frontend SHALL give every text and control token pair listed in the contrast test
   a contrast ratio of at least 4.5:1, including Coral_Text on the card, background, muted
   and tint surfaces, and the button foreground on Coral_Text.
2. THE Frontend SHALL give the focus ring and the input boundary a contrast ratio of at
   least 3:1 against the adjacent colours.
3. THE Frontend SHALL use Coral_Surface only for a surface that carries no text, or only
   text of 24 px or larger (or 18.66 px or larger and bold) at a ratio of at least 3:1,
   and SHALL use no light-weight text on any coral surface.
4. THE Frontend SHALL extend the Contrast_Test with every new Token pair this feature
   introduces.
5. THE Frontend SHALL keep every Status_Badge value visually distinct from every other
   value of the same state type and SHALL NOT convey a state by colour alone (requirements
   9.6 and 10.10 of `ui-integration-and-demo-readiness`).
6. IF any Token pair falls below its threshold, THEN THE Contrast_Test SHALL fail.

### Requirement 3: Heading typeface

**User Story:** As a Candidate or Referrer who knows the Hasoub site, I want headings that
look like the site's, so that the Platform feels like part of the same brand.

#### Acceptance Criteria

1. THE Frontend SHALL render Latin headings and the product name in the Heading_Face, and
   SHALL render Latin body text in the existing body face.
2. THE Frontend SHALL load the Heading_Face from the application's own build output and
   SHALL NOT request it from a third-party server at run time.
3. THE Frontend SHALL use a Heading_Face whose licence allows the project to bundle and
   serve it.
4. WHILE the Supported_Language is Arabic or Hebrew, THE Frontend SHALL render headings
   in the existing Arabic or Hebrew face with no letter spacing and no case transform.
5. THE Frontend SHALL render every character of every locale file with a glyph, with no
   missing-glyph placeholder (requirement 9.18 of `ui-integration-and-demo-readiness`
   still holds).
6. IF the Heading_Face fails to load, THEN THE Frontend SHALL show headings in the body
   face with no layout that overflows its container.

### Requirement 4: Brand mark and favicon

**User Story:** As a user, I want to see the Hasoub mark in the header and the browser
tab, so that I know I am in the Hasoub product.

#### Acceptance Criteria

1. THE Frontend SHALL show the Brand_Mark and the product name in the App_Shell header and
   on the public pages, and the mark SHALL be an accessible element with a text
   alternative or be hidden from assistive technology when the name is adjacent.
2. THE Frontend SHALL use the Brand_Mark file supplied by HasoubLabs and SHALL NOT ship a
   redrawn or approximated version of it.
3. THE Frontend SHALL replace the favicon with one built from the Brand_Mark.
4. WHILE the Brand_Mark file has not been supplied, THE Frontend SHALL keep a generic
   header mark and a generic favicon that is not the logo of any third-party product, and
   no other requirement of this feature SHALL be blocked by its absence.
5. THE Frontend SHALL NOT display the name, logo or assets of any third-party product
   (requirement 9.19 of `ui-integration-and-demo-readiness`).
6. WHILE the direction is right-to-left, THE Frontend SHALL place the Brand_Mark at the
   start edge of the header, as the mirror image of its left-to-right placement.
7. IF the Brand_Mark image fails to load, THEN THE Frontend SHALL still show the product
   name as text in the header.

### Requirement 5: Brand band on the home page

**User Story:** As a signed-in user, I want the first page I see to carry the Hasoub
identity, so that the Platform greets me as part of the brand.

#### Acceptance Criteria

1. THE Frontend SHALL show a Brand_Band at the top of the home page of each Role,
   containing the product name and a one-line tagline, with the page's own Page_Header
   keeping the page's level-one heading.
2. THE Brand_Band SHALL be a flat colour with no gradient, texture, image or animation
   (requirement 9.7 of `ui-integration-and-demo-readiness` still holds).
3. THE Brand_Band SHALL use a coral that gives its text a contrast ratio of at least 4.5:1.
4. THE Brand_Band SHALL appear on no other page, and SHALL NOT replace or duplicate the
   Page_Header of a page.
5. THE Frontend SHALL have exactly one level-one heading on each page, including the home
   pages with a Brand_Band (requirement 10.7 of `ui-integration-and-demo-readiness`).
6. THE Frontend SHALL take the tagline from the translation files, using the existing
   tagline string that has an entry in English, Arabic and Hebrew (requirement 10.11 of
   `ui-integration-and-demo-readiness`).
7. THE Brand_Band SHALL show all its content on a Narrow_Viewport without horizontal
   scrolling and without clipping.
8. IF the tagline key is missing in the selected Supported_Language, THEN THE Frontend
   SHALL show the English tagline and SHALL NOT show the key itself.

### Requirement 6: No change in behaviour or layout logic

**User Story:** As a maintainer, I want the rebrand to touch only appearance, so that it
cannot break a flow.

#### Acceptance Criteria

1. THE Frontend SHALL keep every route, API call, form, validation rule and translation
   key unchanged.
2. THE Frontend SHALL keep the right-to-left mirroring, the touch targets of at least 44
   by 44 CSS pixels on a Narrow_Viewport, the keyboard order and the focus indicator
   behaviour of `ui-integration-and-demo-readiness`.
3. IF the existing Frontend test suite fails after this feature for any reason other than a
   test that asserts a changed Token value or the mark, THEN THE change SHALL NOT be
   accepted.
4. THE Frontend SHALL NOT add a runtime dependency other than a typeface package for the
   Heading_Face.

### Requirement 7: Verification

**User Story:** As a reviewer, I want evidence the new look is readable and correct in
every language, so that I can approve it without opening every page.

#### Acceptance Criteria

1. THE change SHALL pass the Frontend's lint, format, type, test and build checks as the
   repository defines them.
2. THE pull request SHALL include screenshots of the sign-in page, the App_Shell with a
   home page of each Role, one table page and one form page, in English and in one
   right-to-left Supported_Language, and one of them on a Narrow_Viewport.
3. THE pull request SHALL state the measured contrast ratio of each accent Token pair.
4. THE pull request SHALL state which Open Question answers it used.
5. IF any of those checks fails, THEN THE change SHALL NOT be merged.

## Amendments to an approved spec

`ui-integration-and-demo-readiness` is approved. This feature changes two of its
criteria. Each is recorded here and in that spec's design when this feature's design is
written, and neither is changed silently.

- **9.19** said "neutral surface colours and a single accent colour". The accent colour
  value changes from burnt orange to Coral_Text. The rule (one accent, no third-party
  assets) is unchanged. A deliberate departure: the Brand_Band is a coral surface, which is
  the same single accent used as a large surface.
- **9.18** says text is rendered in a typeface with glyphs for every character. Latin
  headings gain a second face, the Heading_Face. Glyph coverage is unchanged because
  Arabic, Hebrew and body text keep their faces.

## Open Questions

1. **Brand_Mark.** Who at HasoubLabs supplies the official mark file and the favicon source,
   and in which format (SVG preferred)?
2. **Heading_Face.** The site uses Lulo Clean One Bold. Does HasoubLabs hold a licence that
   lets the project bundle it, or do we use a free, openly licensed stand-in (for example
   Montserrat)?
3. **Match with the site.** Must the Platform match hasoub.org exactly (same coral, same
   face) or only share the palette? Requirement 2 already forces a darker coral for text,
   so an exact match is not possible for text.
4. **Tagline.** The existing tagline strings (English "Connecting community talent with
   tech careers", plus Arabic and Hebrew) are reused. Does HasoubLabs want different
   wording? The design assumes not.
5. **Dark mode.** Is dark mode wanted later? It is out of scope here.

## Out of Scope

- New screens, routes, features, API changes or any backend service change.
- Credits, community and company pages, which are a separate proposal in
  `docs/roadmap.md`.
- Dark mode.
- Photography, illustration, decorative textures or animation.
- Changing the hasoub.org site itself.
- A marketing or public landing site beyond the Brand_Band on existing home pages.

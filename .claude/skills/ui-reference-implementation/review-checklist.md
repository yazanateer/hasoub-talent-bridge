# UI review checklist

Run after every UI change, and when asked to review UI. Report each item as
pass / fail / n.a. with one line of evidence. A task is not done while any
item fails.

## 1. Pattern fidelity
- [ ] Named the page pattern followed (List, Detail, Single-task form,
      Multi-field form, Guidance); layout, hierarchy, widths and spacing
      match `visual-principles.md` at ≥ 1024 px.
- [ ] Anything without a defined pattern is listed as "derived".
- [ ] No landing-page styling inside the app: no gradients, glows, grid
      backgrounds, oversized type, decorative icons, entrance animation,
      shadows above `shadow-xs`.
- [ ] No third-party branding, logos, product names or copied copy.
- [ ] Only semantic colour tokens; no hex/palette classes; at most one
      accent-emphasised element per region.

## 2. Behaviour unchanged
- [ ] `git diff` shows no changes to query hooks, API clients, Zod schemas,
      query keys, mutation payloads, route paths, or backend files — or each
      such change is required by the approved task and named in the report.
- [ ] No feature, control, link or state removed.
- [ ] No mock/sample data outside `src/test/`.
- [ ] Route guards in `App.tsx` unchanged; role logic still from
      `useSession()`; no role-restricted data newly rendered.
- [ ] Existing `data-testid`s preserved; no test weakened or deleted to pass.

## 3. Navigation
- [ ] Every link/route reached from the changed UI resolves (path
      constants from `lib/<domain>/paths.ts`, no hard-coded URLs).
- [ ] Active nav item has `aria-current="page"`; back links go to the
      right parent.
- [ ] Each role sees only its own navigation.

## 4. States
- [ ] Loading, empty, error (with retry where refetchable) and
      not-available states render in place for every data region.
- [ ] Mutations show pending state and disable double-submit; errors map
      through the domain `errors.ts`.

## 5. Localization and RTL
- [ ] No hard-coded display string (including aria-label, placeholder,
      title, alt). Quick scan:
      `git diff -U0 -- 'frontend/src/**/*.tsx' | grep -nE '>[^<{]*[A-Za-z]{3,}[^<{]*<|(aria-label|placeholder|title|alt)="[A-Za-z]'`
- [ ] New keys exist in `en.json`, `ar.json` and `he.json`
      (`i18n/locales.test.ts` passes).
- [ ] No physical direction classes added:
      `git diff -U0 -- frontend/src | grep -nE '\b(ml|mr|pl|pr|left|right)-[0-9a-z]|text-(left|right)|rounded-(l|r)-|border-(l|r)\b'`
- [ ] Directional icons flip in RTL; layout checked in EN (LTR) and AR or HE
      (RTL), including column order and alignment.
- [ ] User/third-party text uses `BidiText`/`dir="auto"`; IDs, URLs,
      emails and amounts are `dir="ltr"`. Checked with a mixed
      Arabic/Hebrew + English value.

## 6. Accessibility
- [ ] Landmarks, one `h1`, ordered headings.
- [ ] Full keyboard path through the change; visible focus everywhere;
      tab order matches visual order in both directions.
- [ ] Every field labelled; errors linked via `aria-describedby` with
      `aria-invalid`; summary `role="alert"`.
- [ ] Dialogs trap focus, close on Escape, return focus, are labelled.
- [ ] Status/meaning never by colour alone; contrast AA for text and
      control boundaries (check muted and accent text).

## 7. Responsive
- [ ] Checked at ~1280, ~900 and ~375 px wide.
- [ ] No horizontal page scroll (tables scroll inside their card only).
- [ ] Mobile keeps every function and the primary action near the top;
      filters reachable; touch targets ≥ 40 px.

## 8. Reuse
- [ ] Searched `src/components/` before adding a component; no new copy of
      an existing badge, card, filter, input class or dialog.
- [ ] New generic components have no domain types, no data fetching, no
      role checks; domain logic stays in domain components / `lib/`.
- [ ] No new npm dependency unless `design.md` names it.

## 9. Checks (run them, from `frontend/`; paste failures verbatim)

```bash
npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build
```

- [ ] lint
- [ ] format:check (run `npm run format` to fix, then re-check)
- [ ] typecheck
- [ ] test
- [ ] build

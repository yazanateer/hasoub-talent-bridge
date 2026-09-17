# Hasoub Talent Bridge — frontend

React single-page app for Hasoub Talent Bridge, the HasoubLabs platform that places community candidates into tech jobs. It talks to the FastAPI backend in `../backend` over `/api`.

Stack: Vite, React 19, TypeScript (strict), Tailwind CSS v4 (`@tailwindcss/vite`), shadcn/ui, react-router (declarative `<BrowserRouter>`), TanStack Query + axios, react-hook-form + zod, react-i18next, Vitest + Testing Library, ESLint (flat config) + Prettier.

## Prerequisites

- Node >= 22 (see `engines`)
- pnpm (exact version in `packageManager`; use `corepack enable` or install it globally). Use pnpm only, not npm or yarn.

## Scripts

| Script              | What it does                                                 |
| ------------------- | ------------------------------------------------------------ |
| `pnpm dev`          | Vite dev server; proxies `/api/*` to `http://localhost:8000` |
| `pnpm build`        | Type-check (`tsc -b`) then production build to `dist/`       |
| `pnpm preview`      | Serve the production build locally                           |
| `pnpm lint`         | ESLint over the whole project                                |
| `pnpm format`       | Prettier write                                               |
| `pnpm format:check` | Prettier check (CI)                                          |
| `pnpm typecheck`    | `tsc -b --noEmit` across the project references              |
| `pnpm test`         | Vitest, single run                                           |
| `pnpm test:watch`   | Vitest in watch mode                                         |

## API access

`src/lib/api.ts` exports an axios instance with `baseURL: "/api"`. In development Vite proxies `/api` to the backend (`vite.config.ts` → `server.proxy`), so the app never hard-codes the backend origin. Server state goes through TanStack Query (`useQuery` / `useMutation`), never raw `useEffect` fetches.

## i18n and RTL

- Languages: English (`en`), Arabic (`ar`), Hebrew (`he`). Resources live in `src/i18n/{en,ar,he}.json`, one flat-ish namespace, dotted keys (`app.title`, `backend.ok`).
- `src/i18n/index.ts` initialises i18next and, on every language change, sets `document.documentElement.lang` and `dir` (`rtl` for `ar` / `he`, `ltr` otherwise). Nothing else should touch `dir`.
- Because the whole document flips direction, write layout with CSS logical properties: use Tailwind `ms-*` / `me-*` / `ps-*` / `pe-*` / `start-*` / `end-*` / `text-start` instead of `ml` / `mr` / `pl` / `pr` / `left` / `right` / `text-left`. `components.json` has `"rtl": true`, so components added through the shadcn CLI already follow this.
- Every user-visible string goes through `t()`. Add the key to all three JSON files in the same change.

## shadcn/ui

Components are generated into `src/components/ui/` (configured in `components.json`; `cn()` is exported from `src/lib/utils.ts`). Add a component with:

```sh
pnpm dlx shadcn@latest add <component>
```

Generated files are owned by this repo: edit them freely, and re-run with `--overwrite` only if you intend to reset.

## Layout

```
src/
  components/ui/   shadcn components
  i18n/            i18next init + translation JSON
  lib/             api client, utils
  pages/           route-level components (+ colocated tests)
  test/            Vitest setup
  App.tsx          route table
  main.tsx         providers + bootstrap
```

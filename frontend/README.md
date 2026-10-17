# Hasoub Talent Bridge — frontend

React single-page app for Hasoub Talent Bridge, the HasoubLabs platform that places community candidates into tech jobs. It talks to the FastAPI backend in `../backend` over `/api`.

Stack: Vite, React 19, TypeScript (strict), Tailwind CSS v4 (`@tailwindcss/vite`), shadcn/ui, react-router (declarative `<BrowserRouter>`), TanStack Query + axios, react-hook-form + zod, react-i18next, Vitest + Testing Library, ESLint (flat config) + Prettier.

## Prerequisites

- Node >= 22 (see `engines`)
- npm (bundled with Node). `package-lock.json` is the source of truth: `npm install` locally, `npm ci` in CI. Do not use pnpm or yarn.

## Scripts

| Script                 | What it does                                                                   |
| ---------------------- | ------------------------------------------------------------------------------ |
| `npm run dev`          | Vite dev server; proxies `/api/<domain>/*` to each backend service (see below) |
| `npm run build`        | Type-check (`tsc -b`) then production build to `dist/`                         |
| `npm run preview`      | Serve the production build locally                                             |
| `npm run lint`         | ESLint over the whole project                                                  |
| `npm run format`       | Prettier write                                                                 |
| `npm run format:check` | Prettier check (CI)                                                            |
| `npm run typecheck`    | `tsc -b --noEmit` across the project references                                |
| `npm run test`         | Vitest, single run                                                             |
| `npm run test:watch`   | Vitest in watch mode                                                           |

## API access

`src/lib/api.ts` exports an axios instance whose `baseURL` is `VITE_API_ORIGIN` (default `/api`, see `.env.example`). Its interceptors attach the stored access token, clear the session and redirect to `/sign-in` on 401, and show `/not-authorized` on 403 without clearing the session. Session state lives in `src/lib/auth/` (`useSession`), and `components/RouteGuard.tsx` guards routes; both are usability aids, the backend enforces every rule. In development Vite proxies each `/api/<domain>` prefix to its backend service and strips the prefix (`vite.config.ts` → `server.proxy`): `/api/identity` → `:8001`, `/api/candidates` → `:8002`, `/api/jobs` → `:8003`, `/api/applications` → `:8004`, `/api/ai` → `:8005`. So `/api/candidates/health/live` reaches candidate-service as `/health/live`, and the app never hard-codes a backend origin. Server state goes through TanStack Query (`useQuery` / `useMutation`), never raw `useEffect` fetches.

## i18n and RTL

- Languages: English (`en`), Arabic (`ar`), Hebrew (`he`). Resources live in `src/i18n/{en,ar,he}.json`, one flat-ish namespace, dotted keys (`app.title`, `backend.ok`).
- `src/i18n/index.ts` initialises i18next and, on every language change, sets `document.documentElement.lang` and `dir` (`rtl` for `ar` / `he`, `ltr` otherwise). Nothing else should touch `dir`.
- Because the whole document flips direction, write layout with CSS logical properties: use Tailwind `ms-*` / `me-*` / `ps-*` / `pe-*` / `start-*` / `end-*` / `text-start` instead of `ml` / `mr` / `pl` / `pr` / `left` / `right` / `text-left`. `components.json` has `"rtl": true`, so components added through the shadcn CLI already follow this.
- Every user-visible string goes through `t()`. Add the key to all three JSON files in the same change.

## shadcn/ui

Components are generated into `src/components/ui/` (configured in `components.json`; `cn()` is exported from `src/lib/utils.ts`). Add a component with:

```sh
npx shadcn@latest add <component>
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

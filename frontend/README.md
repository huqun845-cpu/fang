# KL Stay Finder AI — UI01–UI12

Premium light enterprise frontend for the KL Stay Finder AI accommodation supply and discovery platform.

## Stack
- Next.js App Router + React + TypeScript
- TanStack Query for server state and refresh
- Lucide icons and a shared design-token CSS system
- API proxy to the FastAPI backend; backend origin remains server-side
- Role/permission resolver and cookie-gated admin routes
- Vitest unit tests and Playwright smoke tests

## UI delivery map
| Batch | Scope | Implementation |
|---|---|---|
| UI01 | Design system | `app/globals.css`, `components/ui` |
| UI02 | Admin shell | `components/layout` |
| UI03 | Dashboard | `app/(admin)/dashboard`, `components/dashboard` |
| UI04 | Property Center | `app/(admin)/properties` |
| UI05 | Acquisition Center | `app/(admin)/acquisition` |
| UI06 | OTA Center | `app/(admin)/ota` |
| UI07 | Inventory Center | `app/(admin)/inventory` |
| UI08 | AI Agent Center | `app/(admin)/agents` |
| UI09 | Host CRM | `app/(admin)/hosts` |
| UI10 | Verification Center | `app/(admin)/verification` |
| UI11 | Public site and property route | `app/(public)` |
| UI12 | Responsive layouts | `app/globals.css` breakpoints |

## Run locally
```bash
cp .env.example .env.local
npm install
npm run dev
```
Set `API_BASE_URL` to the FastAPI service URL. The UI proxies `/api/backend/*` to that service.

## Validation
```bash
npm run typecheck
npm run lint
npm test
npm run test:e2e
npm run build
```

## Backend contract and integration status
The frontend currently uses the existing B01–B10 API surface where available:
- `GET /health`
- `GET /api/v1/sources`
- `GET /api/v1/tasks`
- `GET /api/v1/tasks/{id}`
- `POST /api/v1/verification/transition`
- `GET /api/v1/properties`

Additional page endpoints are referenced as forward contracts and must be implemented server-side before those modules can show data: `/api/v1/dashboard/summary`, `/api/v1/inventory`, `/api/v1/agents/runs`, `/api/v1/hosts`, `/api/v1/verifications`, `/api/v1/auth/session`, `/api/v1/auth/login`.

**Important:** the current B01–B10 backend scaffold does not yet provide authentication/session/RBAC endpoints or every page endpoint. Admin route middleware is a UI gate, not a security boundary. Every protected operation must be authorized by the backend before production. No demo inventory or fabricated availability/prices are used.

## Security notes
- Backend API origin is configured server-side; browser requests go through the same-origin proxy.
- Session cookie name is configurable with `AUTH_COOKIE_NAME`.
- `lib/auth/permissions.ts` provides role-to-permission evaluation; connect its grants to authoritative backend claims before production.
- OTA secrets must remain in backend secret storage, never in frontend environment variables.
- The public search form currently provides the UI and query navigation; live result cards/maps require a search API contract and provider-backed map key configuration.

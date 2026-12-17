# MediClaim AI — Frontend

React + TypeScript + Vite frontend for the **MediClaim AI** human-in-the-loop claim assessment workbench.

## Prerequisites

- Node.js 20+ and npm
- FastAPI backend running locally on `http://127.0.0.1:8000` (see [docs/development_guide.md](../docs/development_guide.md))

## Local Development

```powershell
cd frontend
npm install
npm run dev
```

In development, [vite.config.ts](vite.config.ts) proxies `/api` and `/health` requests to `http://127.0.0.1:8000` so the frontend communicates with FastAPI on the same origin without modifying backend CORS settings.

## Available Scripts

- `npm run dev` — Start the Vite dev server (`http://localhost:5173`)
- `npm run typecheck` — Run TypeScript type checking (`tsc -b --noEmit`)
- `npm run test` — Run Vitest unit and component tests
- `npm run build` — Run TypeScript check and build production assets to `dist/`

## Guardrails

- Synthetic or anonymized data only.
- Never performs client-side financial calculations or rounds/infers monetary totals.
- Advisory human-review platform only: never implements autonomous claim approval/rejection or fraud verdicts.

# ForemanFlow, software

The Windows app of ForemanFlow. `src` holds its interface, `src-tauri` the shell in Rust. The website plays its demo with the same interface.

## Start the interface alone

1. In `backend`: `uv run python -m app.main`
2. In the folder above: `npm ci` once
3. Here: `npm run dev`, then open http://localhost:3000. The service accepts only this address.

Copy `.env.example` to `.env` to use another service.

## Commands

| Command | What it does |
|---|---|
| `npm run build` | Checks the types and builds into `dist` |
| `npm run types`, `npm run lint`, `npm test` | Checks |
| `npx playwright test` | Browser tests on port 3100. They need a service on port 8123 with `ALLOWED_ORIGINS=http://localhost:3100`, `SMALL_MODELS_ENABLED=false` and its own `DATA_DIR`. `VITE_API_BASE` names another service, `E2E_ADDRESS` another app server |
| `npm run api` | Rebuilds the API types from the backend |
| `npm run demo` | Saves a synthetic company through the API; `-- --run` also starts a run, `-- --record` saves it for the tests |

## The app itself

`node scripts/app/stage.mjs` once, then `npx tauri dev`. It starts the service by itself.

| File in `src-tauri/src` | Task |
|---|---|
| `service.rs` | Starts, watches and stops the service: free port, new token, Windows job |
| `setup.rs` | Fetches Python, packages and models, and repairs them |
| `updates.rs`, `back.rs` | Updates, and the way back to the version before |
| `computer.rs`, `data.rs`, `report.rs` | Check of the computer, the user's data, the problem report |
| `folders.rs`, `prefs.rs`, `links.rs` | Folders, choices, and the web addresses that may open |

A new command must also stand in `build.rs` and `capabilities/main.json`.

| Test with a real window | What it does |
|---|---|
| `node scripts/app/check.mjs`, `run.mjs` | Protection of the service, killing the app, closing during a run |
| `node scripts/app/setup.mjs`, `settings.mjs` | The first start with a cut connection, and the settings |
| `node scripts/app/install.mjs`, `update.mjs` | A real installer: set up, run, update, way back, remove |

## Where answers come from

`src/api/transport.ts` has one `send` that works like `fetch`. `live.ts` asks the service. The website sets a transport that plays a stored run. The console does not know the difference.

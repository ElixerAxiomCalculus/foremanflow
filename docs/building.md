# Building

## You need

- Windows 10 or 11, 64-bit
- [Node 22](https://nodejs.org), [Rust](https://rustup.rs) with the MSVC build tools, and [uv](https://docs.astral.sh/uv/)
- Chrome or Edge for the PDF export and its tests

## Folders

| Folder | What it holds |
| --- | --- |
| `backend` | The service: Python 3.12, FastAPI |
| `frontend-software/src` | The interface: React and TypeScript |
| `frontend-software/src-tauri` | The Windows shell: Rust, Tauri 2 |
| `scripts` | Version, changelog, licences and release files |

## Run the app during development

```powershell
npm ci
cd frontend-software
node scripts/app/stage.mjs
npx tauri dev
```

`stage.mjs` fetches the pinned uv program, checks it and collects the code of the service. The app then opens its guide and sets up Python by itself. Set `FOREMANFLOW_DATA_DIR` to a folder of your own to keep test data apart.

## Work without the shell

```powershell
cd backend
uv sync --frozen
uv run python -m app.main
```

In a second window: `npm run dev` in `frontend-software`, then open <http://localhost:3000>. The [README of the service](../backend/README.md) explains its settings.

## Tests

```powershell
# backend
uv run ruff check . ; uv run ruff format --check . ; uv run mypy app
uv run pytest -n 4
uv run python scripts/synthetic_figures.py    # the same figures as before? --near on another processor

# frontend-software
npm run lint ; npm run types ; npm test
npx playwright test                           # needs a service, see its README

# frontend-software/src-tauri
cargo fmt --check ; cargo clippy --all-targets -- -D warnings ; cargo test
```

## Build an installer

```powershell
cd frontend-software
npx tauri build --config '{\"bundle\":{\"createUpdaterArtifacts\":false}}'
```

The installer is in `src-tauri/target/release/bundle/nsis`. Without `createUpdaterArtifacts: false` the build asks for the private updater key, which only the maintainer has.

Two tests drive a real installation. They refuse to start when ForemanFlow is already installed.

```powershell
node scripts/app/install.mjs <installer> <empty folder>     # install, set up, run, compare, remove
node scripts/app/update.mjs <work folder> <empty folder>    # update twice, the second one is broken on purpose
```

## Change the packages

After a change in a lock file run `node scripts/notices.mjs` in the main folder. It needs the installed packages of all three languages, and stops when a licence is unknown.

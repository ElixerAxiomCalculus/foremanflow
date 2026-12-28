# ForemanFlow backend

This service compares one company with similar firms. It estimates the production frontier of the industry, explains the gaps in cost, technology and market position, and returns a report in which every figure leads back to a source. It runs on one Windows computer. The first industry is ball bearings.

Every module, agent and method is listed in `config/architecture.yaml`. In the Windows app this service starts by itself; this page is for work on the code.

## What you need

| Item | Needed for | Without it |
| --- | --- | --- |
| Windows 10 or 11, Python 3.12, [uv](https://docs.astral.sh/uv/), Git | everything | the service does not start |
| Google Chrome or Microsoft Edge | PDF reports, pages that need a browser | JSON and HTML reports still work |
| [Ollama](https://ollama.com) with `qwen3:8b` | freer wording in the report | fixed sentences are used; the figures are the same |
| 16 GB of memory | small models and Ollama together | see "Known limits" |
| About 20 GB of disk space | packages (3 GB), small models (6 GB), download space | |

## Set up

In PowerShell, from this folder:

```powershell
uv sync --frozen
ollama pull qwen3:8b
uv run python scripts/fetch_models.py
uv run python scripts/doctor.py
```

`fetch_models.py` downloads the small models once, at pinned versions. After that the service never downloads a model. `doctor.py` prints one line for each check and never prints a key. Dummy keys give a warning, not a failure.

## Settings

All settings are in one file, `.env`, in this folder. Git ignores it. If it is missing, the defaults below are used. To create it, copy this block:

```ini
APP_ENV=development
LOG_LEVEL=INFO
API_HOST=127.0.0.1
API_PORT=8000
API_TOKEN=dummy_replace_me
ALLOWED_ORIGINS=http://localhost:3000
ALLOWED_HOSTS=

DATA_DIR=./data
DATABASE_URL=sqlite:///./data/store.db
CHECKPOINT_DB=./data/checkpoints.db
VECTOR_DIR=./data/index

OLLAMA_ENABLED=true
OLLAMA_HOST=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3:8b
OLLAMA_NUM_CTX=8192
OLLAMA_SEED=7

SMALL_MODEL_DEVICE=cpu
HF_HOME=./data/models

SEC_CONTACT_NAME=dummy_replace_me
SEC_CONTACT_EMAIL=dummy_replace_me
EPO_OPS_KEY=dummy_replace_me
EPO_OPS_SECRET=dummy_replace_me
OPENALEX_API_KEY=dummy_replace_me
COMTRADE_API_KEY=dummy_replace_me
```

A value that contains `dummy_replace_me` counts as not set. That source reports "not configured" and the run goes on without it.

| Variable | Purpose | Where to get it |
| --- | --- | --- |
| `APP_ENV` | Name of the environment | Your choice |
| `LOG_LEVEL` | Detail of the log | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `API_HOST`, `API_PORT` | Address of the service | Keep `127.0.0.1` unless `API_TOKEN` is real |
| `API_TOKEN` | Password of the API | Make one: `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `ALLOWED_ORIGINS` | Web pages that may send POST requests, separated by commas; other pages get error 403 | Address of your front end |
| `ALLOWED_HOSTS` | More host names the service answers to, separated by commas; `localhost`, `127.0.0.1` and `API_HOST` always work, any other name gets error 421 | Empty on one computer |
| `ENGINE_STALL_SECONDS` | Seconds without any work before a frozen engine worker is replaced | Keep the default, 45 |
| `DATA_DIR`, `DATABASE_URL`, `CHECKPOINT_DB`, `VECTOR_DIR` | Where data is kept | Keep the defaults |
| `OLLAMA_ENABLED` | Use of the language model | `true` or `false` |
| `OLLAMA_HOST`, `OLLAMA_MODEL` | Address of Ollama and model name | `ollama list` shows the name |
| `OLLAMA_NUM_CTX`, `OLLAMA_SEED` | Context length and fixed seed | Keep the defaults |
| `SMALL_MODEL_DEVICE` | Device for the small models | `cpu` |
| `HF_HOME` | Folder of the small models | Keep the default |
| `SEC_CONTACT_NAME`, `SEC_CONTACT_EMAIL` | Contact that SEC EDGAR asks every automatic client to send | Your own name and email; no account is needed |
| `EPO_OPS_KEY`, `EPO_OPS_SECRET` | Patent search, see "Patents from EPO" | Register an app at [developers.epo.org](https://developers.epo.org) |
| `OPENALEX_API_KEY` | Research papers | Account settings at [openalex.org](https://openalex.org) |
| `COMTRADE_API_KEY` | Trade figures | Subscription at [comtradedeveloper.un.org](https://comtradedeveloper.un.org) |

The contact name and email go to SEC EDGAR only. World Bank, GLEIF and GDELT need no key.

With the dummy `API_TOKEN` the service listens on this computer only and refuses to start on any other address. With a real token, every API request needs the header `Authorization: Bearer <token>`.

## Start the service

```powershell
uv run python -m app.main
```

The interactive API page is at <http://127.0.0.1:8000/docs>. To send POST requests from that page, add `http://127.0.0.1:8000` to `ALLOWED_ORIGINS`. Stop the service with Ctrl+C. A run that was interrupted continues from its last finished step at the next start.

## Run a demo

```powershell
uv run python scripts/run_demo.py              # a company with accounts
uv run python scripts/run_demo.py --plan-only  # a start-up with only a plan
uv run python scripts/run_demo.py --no-qwen    # without the language model
```

The demo uses invented firms, approves the three gates by itself, asks one follow-up question and saves the report as JSON, HTML and PDF in `data/demo`.

## Use the API

1. `POST /companies` saves the company form. `POST /chat/intake` fills the same form from messages.
2. `POST /imports` adds files: a panel of firms, annual reports, presentations, news and others.
3. `POST /runs` starts a run. `GET /runs/{run_id}/events` streams its progress.
4. The run stops at three gates: C1 confirms the scope, C2 the peers and data, C3 the final report. Answer with `POST /runs/{run_id}/approvals/{gate}`.
5. `GET /reviews` lists doubtful items for a person to decide. `POST /reviews/{item_id}` saves the decision.
6. `GET /runs/{run_id}/report?format=json`, `html` or `pdf` returns the report.
7. `POST /runs/{run_id}/questions` answers a follow-up question from the checked findings.
8. `GET /evidence/{record_id}` shows the source of a figure.
9. `GET /companies` and `GET /runs` list what is stored, newest first. `GET /runs` accepts `company_id`, `status`, `limit` and `offset`.
10. `POST /runs/{run_id}/cancel` ends a run that is not finished.
11. `GET /intake/form` describes the company form, and `GET /imports` lists the files. Private files appear only with the `company_id` of their owner.

`data/templates/bearing_panel.csv` shows the layout of a panel file. Files from NSE and BSE must be downloaded by hand and imported, because their terms for automatic collection are not confirmed.

## Patents from EPO

With `EPO_OPS_KEY` and `EPO_OPS_SECRET` set, every run that may use outside sources searches the patents of each approved peer in EPO Open Patent Services. An answer is used again for 180 days.

- The search uses the firm name without its legal form. Only patents that name exactly this firm as an applicant are kept, so patents filed by a parent company are not counted.
- One invention is counted for each patent family. The first 200 publications of a firm are read (`max_pages` in `config/sources.yaml`); the total is stored beside it.
- A firm without a hit has "unknown" patents, not zero.
- EPO allows as few as 5 searches a minute when it is busy, and the service waits that long. With many peers this can add some minutes to a first run.

## Test

```powershell
uv run pytest -n 8               # offline tests; no keys and no models needed
uv run pytest -m models          # the real small models
uv run pytest -m live            # one request to each source whose key is real
uv run ruff check .
uv run ruff format --check .
uv run mypy app
uv run python scripts/evaluate.py   # quality gates; writes data/EVALUATION.md
```

If pytest cannot open its temporary folder, give it another one: `--basetemp C:\temp\frontier-tests`.

After changing a prompt, a model or the engine, run `scripts/evaluate.py`. Until the change has been evaluated, the regression gate blocks it. `--save-baseline` accepts the new results as the reference.

## Known limits

- No full report on a real bearing company exists yet. A live run stopped short of the cost comparison because the panel, costs and product data were missing; other results come from synthetic firms and published tables. The quality gates that need real documents or hand-made labels are listed as "not measured" by `scripts/evaluate.py`.
- SEC EDGAR, OpenAlex, UN Comtrade, World Bank, GLEIF, GDELT and EPO have been tried live. The column maps for Prowess and Capitaline are not confirmed, because no real export was available.
- US companies do not report employee, material and power cost in their SEC data. They can be shown, but they cannot enter the default frontier.
- An annual report saved as HTML is read as one page, so its statements are not found there. Use the PDF.
- The technology list and its weights are a draft that needs approval. Reports say so.
- On synthetic industries, about four in ten firms that the leading-group rule names are not truly leading. Raw DEA does worse. Treat the leading group as a list to examine.
- With 16 GB of memory, run one thing at a time: the service or the evaluation. Two of them together can run out of memory.
- A run takes about one to three minutes on synthetic data. Real annual reports take longer to read.
- On the development computer Windows sometimes froze an engine worker while it started or opened a file. A worker that does no work for 45 seconds (`ENGINE_STALL_SECONDS`) is replaced and its calculation runs once more. A long calculation that is still working is never stopped.
- Small models that are idle are released when less than 2.5 GB of memory is free (`config/models.yaml`). Loading them again takes some seconds and changes no result.
- All runs share one computer and one local SQLite store. The service is not built for many users.
- PDF export and pages that need a browser use the installed Chrome or Edge.

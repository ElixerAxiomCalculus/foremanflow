# How it works

## The question

A production frontier is the best that observed firms achieve: the highest sales for given costs. ForemanFlow estimates this frontier for one industry and measures how far a company is from it. The method is the same for every industry; only the technology part and the industry codes are limited to bearings and some manufacturers. The five figures are net sales on one side, and materials, employees, net fixed assets, and power and fuel on the other.

## The run

| Step | What happens | Who decides |
| --- | --- | --- |
| 1 Company profile | Collects your details in a chat or a form | |
| 2 Scope and variables | Finds the business, the industry codes and the figures | **C1: you** |
| 3 Peers | Finds similar firms, with a reason for each | **C2: you** |
| 4 Plan and fetch | Asks the public sources for what is missing | |
| 5 Store and read documents | Keeps each file with its origin, and reads text and tables | |
| 6 Extract information | Takes figures with page and quote | |
| 7 Normalise and check | Brings units, currencies and years together, and finds contradictions | |
| 8 Freeze the panel | From here on the data does not change | |
| 9 Analyse | Calculates | |
| 10 Draft claims | Writes each finding as a statement with its sources | |
| 11 Check claims | Compares each statement with the calculation | |
| 12 Word and assemble | Makes the report | **C3: you** |
| 13 Deliver and learn | Exports, and answers questions | |

## The calculation

Three families of methods look at the same firms:

- **Data envelopment analysis (DEA)** makes no assumption about the shape of the frontier. A bootstrap corrects its bias and gives the range.
- **Stochastic frontier analysis (SFA)** separates bad luck from inefficiency.
- **StoNED** joins both ideas.

A firm is called leading only when the methods agree. On synthetic industries, where the truth is known, 62 to 64 percent of the firms named this way are truly leading, against 51 to 53 percent for DEA alone.

## What the models do

Small models read documents: they find the pages, the tables and the right words. The language model Qwen understands your sentences and words the report. It never calculates. Each figure in its text is compared with the calculation, and a sentence that fails is replaced by a fixed one. Without Qwen the figures are identical.

Text from the internet or from a file never becomes an instruction for the model.

## The parts

The service has 26 modules with 125 agents and 375 sub-agents. An agent is a small part with one task, and most are plain code or mathematics. `backend/config/architecture.yaml` lists each one with its method.

- `backend/app/control`: plan, approvals, limits and the gate to the outside
- `backend/app/intake`: company, scope and peers
- `backend/app/acquisition`: sources, pages and documents
- `backend/app/repository`: the store of sources and values
- `backend/app/domain`: finance, company, technology and market facts
- `backend/app/analysis`: the calculations
- `backend/app/assurance`: the checks
- `backend/app/delivery`: charts, report and answers
- `backend/app/operations`: records of runs, and industry packs

## How far it was tested

| Test | Result |
| --- | --- |
| Two published DEA studies | The same scores, rank correlation 1.000 |
| Published SFA and StoNED examples | The same results, apart from the last digits |
| The same input twice on one computer | Identical figures |
| The same input on another kind of processor | The same leading firms and statements; the scores of SFA, one of the models, moved by up to 0.008 |
| With and without Qwen | Identical figures |
| Statements with a source, synthetic run | 77 of 77 figures |
| An invented software company with 30 invented peers | Runs to the report; the figures are the same with or without the bearing example beside it |
| Reading real annual reports | **not measured** |
| Finding the right peers | **not measured** |
| Judging technology | **not measured** |

`backend/scripts/evaluate.py` repeats the measured tests. The tables of the studies belong to their authors, so they are not in this repository; `backend/tests/replication` names their sources.

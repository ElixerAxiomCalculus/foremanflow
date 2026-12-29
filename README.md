# ForemanFlow

ForemanFlow shows a founder where the costs of the company stand against the best observed peers, and opens the source of every figure. It runs completely on your own Windows computer, without an account.

*ForemanFlow estimates how efficient a company is against the best observed peers. It is not related to The Foreman (server management) or the Procfile tool named Foreman.*

![A finished report about an invented company: the cost score with its range beside a chart of sales against inputs](docs/images/report.png)

*A real run of the software with invented companies.*

## Download

**[Download ForemanFlow for Windows](https://github.com/ElixerAxiomCalculus/foremanflow/releases/latest/download/ForemanFlow-Setup.exe)** (Windows 10 22H2 or Windows 11, 64-bit)

The link works from the first published release on. The installer is not signed with a paid certificate yet, so Windows may show a blue warning about an unknown publisher. Compare the SHA-256 value of your file with the one on the [release page](https://github.com/ElixerAxiomCalculus/foremanflow/releases) before you open it, and leave the protection of Windows switched on:

```powershell
Get-FileHash ForemanFlow-Setup.exe
```

Later versions install themselves when you agree.

## What you need

The installer is small. At the first start you choose a size, and the app fetches the rest. You can change the size later.

| Size | What it gives | Computer | What is fetched |
| --- | --- | --- | --- |
| Basic | All calculations, and reports with fixed sentences | 8 GB of memory | 0.6 GB, which take 1.8 GB on the disk |
| Full | Basic, and small models that read your documents | 16 GB of memory | 6.3 GB of models more, and the packages that run them |
| Full with Qwen | Full, and a language model that reads your sentences and words the report | 16 GB of memory and a graphics card with 8 GB | 5.2 GB more, and Ollama (2.1 GB) if you do not have it |

## First steps

1. Open the installer. It needs no administrator rights.
2. Follow the seven steps of the guide. It checks your computer and recommends a size.
3. Choose **Try the synthetic demo**. It uses invented companies and needs no keys.
4. Then choose **Analyse my company**. The [user guide](docs/user-guide.md) shows what to prepare.

Research papers, patents, trade figures and the accounts of US-listed companies need your own free accounts. [Data keys](docs/data-keys.md) shows how to get them. All are optional.

## What is sent outside

Your figures never leave your computer. For public data, ForemanFlow sends names of peer firms, search words, and product and trade codes to public services. Every request is searched for your company's name and figures first, and stopped if it holds them. There is no telemetry. [Privacy](docs/privacy.md) lists every service.

## How it works

A run has 13 steps. It stops three times, and goes on only when you approve.

```mermaid
flowchart LR
  s1[1 Company profile] --> s2[2 Scope and variables] --> C1{{C1 You approve the scope}}
  C1 --> s3[3 Peers] --> C2{{C2 You approve the peers}}
  C2 --> s4[4 Plan and fetch] --> s5[5 Store and read documents] --> s6[6 Extract information] --> s7[7 Normalise and check]
  s7 --> s8[8 Freeze the panel] --> s9[9 Analyse] --> s10[10 Draft claims] --> s11[11 Check claims]
  s11 --> s12[12 Word and assemble] --> C3{{C3 You approve the report}} --> s13[13 Deliver and learn]
```

The figures come from published methods (data envelopment analysis, stochastic frontier analysis and StoNED), not from a language model. The model only words sentences. Without it the figures are the same. [How it works](docs/how-it-works.md) explains more.

## Status and limits

- It was tested on synthetic companies and on published examples. On two published studies it gives the same ranking, with a rank correlation of 1.000.
- It has **not** been measured on real annual reports yet. How well it reads them, finds peers and judges technology is unknown.
- In synthetic tests, about four in ten firms that it names as leading are not truly leading. The usual simple method does worse, with about five in ten. Treat the leading group as a list to examine.
- The cost comparison works for any industry with a good peer file. The technology part and the industry codes exist only for bearings and some manufacturers; for every other industry the technology part stays empty and says so.
- The list of technologies and their weights is a draft.
- Results are benchmarks against observed firms. They are not forecasts and not advice.

## Build it from source

```powershell
git clone https://github.com/ElixerAxiomCalculus/foremanflow
cd foremanflow
npm ci
cd frontend-software
node scripts/app/stage.mjs
npx tauri dev
```

This needs Node 22 and Rust. [Building](docs/building.md) shows all steps, the tests and the folders. To take part, read [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

ForemanFlow has the [MIT licence](LICENSE). The works it is built on keep their own; [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) lists them. Data from outside services is not covered by the MIT licence.

This product includes software developed by UncleCode (https://x.com/unclecode) as part of the Crawl4AI project (https://github.com/unclecode/crawl4ai).

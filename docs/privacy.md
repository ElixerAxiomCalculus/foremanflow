# Privacy

ForemanFlow runs on your computer. There is no account, no server of ours and no telemetry. The project receives nothing about you.

## What leaves your computer

| Service | What for | What it receives |
| --- | --- | --- |
| SEC EDGAR | Figures of companies listed in the USA | Company numbers, and the contact name and email that you give for it |
| OpenAlex | Research papers | Search words about products and technologies, and your key |
| EPO Open Patent Services | Patents | Names of peer firms, and your key |
| UN Comtrade | Trade figures | Trade codes and years, and your key |
| GLEIF | Who owns whom | Names of peer firms |
| GDELT | News links | Search words and names of peer firms |
| World Bank | Prices and exchange rates | Codes of the series |
| Web pages of peer firms | Their own published facts | Only the request for the page |
| GitHub, PyPI, Hugging Face, PyTorch, Ollama | Updates, packages and models | Only the request for the file |

Like every web server, these services see your internet address. They follow their own privacy rules.

Requests carry the name `ForemanFlow` with its version and the address of this repository. SEC EDGAR also gets your contact, because it asks for it.

## What never leaves it

Your company's name, your figures, your files, your reports and your questions. Before a request leaves, it is searched for the name and the figures of your company, and stopped if it holds them. The language model runs on your computer too.

A run with stored data only asks no data service at all.

## What is stored

Everything is in `%LOCALAPPDATA%\ForemanFlowData`: companies, runs, documents, keys and logs in `user`, and the fetched programs and models beside it. It is **not encrypted**. Anyone who can use your Windows account can read it. BitLocker or device encryption protects it if the computer is lost.

**Settings, Your data** exports or deletes it.

## Problem reports

The app writes a report only when you ask, without keys, company names and figures. Read it before you send it yourself. Nothing is sent by the app.

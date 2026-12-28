# Data keys

ForemanFlow is free and open source, so there is no company server paying for data. You use your own free accounts. Your keys stay on this computer. Paid plans of these services are optional and give more requests.

Every key is optional. Set them in the guide or later in **Settings, Data sources**. **Test** sends one small request and says whether the key works.

| Source | What it gives | Without it |
| --- | --- | --- |
| SEC EDGAR | Yearly figures of companies listed in the USA | They cannot be found as peers |
| OpenAlex | Research papers | The technology part has no papers |
| EPO Open Patent Services | Patents | Everything about patents stays unknown |
| UN Comtrade | Imports and exports of whole countries | The market part has no trade figures |

GLEIF, GDELT and the World Bank need no key.

The steps were read on the pages of the services on 28 December 2026. If one has changed, please open an issue.

## SEC EDGAR

No account is needed. The SEC asks automatic programs for a [name and an email address](https://www.sec.gov/os/accessing-edgar-data). Both go to the SEC only.

## OpenAlex

1. Create a free account at [openalex.org](https://openalex.org) and confirm your email address.
2. Open [Settings, API key](https://openalex.org/settings/api-key).
3. Copy the key into the app.

The free plan covers 1 dollar of use a day.

## EPO Open Patent Services

1. [Register](https://developers.epo.org/user/register) and choose the free access.
2. The EPO may check your account first. This can take a while. Choose *Waiting for approval* in the app; it reminds you later, and works without patents until then.
3. Log in, open **My Apps** and add an app.
4. Copy its key and its secret into the app.

The free plan covers 4 GB a week.

## UN Comtrade

1. Create a free account and log in at [comtrade.un.org](https://comtrade.un.org).
2. Open [My API Portal](https://comtrade.un.org/MyComtrade/APIPortal) and choose **Generate API Key**.
3. Copy the key into the app.

## Limits and paid plans

The app stays below the free limits. If you have a paid plan, raise your own limit in the settings. This can cost money at the service. The app never goes above the limit that you set.

## Where the keys are

In the file `%LOCALAPPDATA%\ForemanFlowData\user\.env`. Only your Windows account may read it. Keys never appear in logs, reports, exports or problem reports.

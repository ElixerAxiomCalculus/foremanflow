# User guide

## The first start

A guide with seven steps opens. You can go back at any time, and close the app in the middle: it continues where you were.

1. **Welcome** and 2. **How it works** say what the app does and what it does not do.
3. **About you**: a name to show, and the contact name and email for SEC EDGAR. The SEC asks automatic programs to say who they are.
4. **Computer check** recommends a size. You may choose another one.
5. **Download** fetches the parts. You can pause it. After a lost connection or a restart it continues.
6. **Data keys** are optional. See [Data keys](data-keys.md).
7. **Ready**: run the synthetic example, or start with your own company.

Try the synthetic example first. Its companies are invented and say so everywhere.

## Prepare your own company

The app asks for these in a chat or a form:

- Name, country, what you sell, and whether it is goods or software and services. The form then asks only for figures that fit.
- For at least one year: net sales, cost of materials, employee cost, net fixed assets, power and fuel. Several years are better.
- Your main products, plants and technologies, if you want the technology part

The cost comparison works for any industry with a good peer file. The technology part and the industry codes exist only for bearings and some manufacturers; for every other industry the technology part stays empty and says so.

## Give the app your peers

Every peer file belongs to one named **peer group**, and your company is compared only with the firms of its own group. A file that you add for a company goes to the group of that company. Another company sees these firms only when you choose the same group for it on the start card. The synthetic example has a group of its own.

Give the app at least one of these:

- **A panel file**: one row for each firm and year. The app has a blank template. This is the surest way.
- **Annual reports of peers as PDF**. This needs the size Full. Check what was read: this part is not measured on real reports yet.
- **Companies listed in the USA** through SEC EDGAR. These do not report employee, material and power cost, so they can be shown but do not enter the main comparison.

Files from NSE and BSE must be downloaded by hand, because their terms for automatic collection are not confirmed.

## The three approvals

| Approval | What you decide |
| --- | --- |
| C1 Scope | Which business is compared, and with which figures. When no industry code is suggested, the page says why |
| C2 Peers | Which firms are fair to compare with, and whether their data is good enough. The page names the peer group. *Large*, *medium* and *small* describe the sales, not the efficiency |
| C3 Report | Whether the report is right to use. The complete draft stands below the question |

You can correct the first two before you approve. Rejecting ends the run. Export and questions open after the third approval.

## Read the report

- **Cost score**: 0.80 means that a mix of observed peers reaches the same sales with 80 percent of your inputs. 1.00 means that no observed mix does better. Above 1.00 the figures claim more than any observed mix achieves; check them first, above all in a plan. Read the range together with the score.
- **Leading peers** are those that several methods agree on. In synthetic tests about four in ten of them were not truly leading.
- **The main difference** is the cost that stands out. The method also lowers all other inputs by one common share. This **general reduction** is no finding about those costs, and the report says so when such a cost is as good as or better than the middle of the peers.
- **Places to look** are only suggestions. The certainty beside them describes the gap, not the suggestion.
- **Parts without a model** lists what ran without the small models or without Qwen, and why. The usual reason is too little free memory: close other programs and start a new run.
- **Open the source** shows the page and quote of a figure, or the calculation it comes from.
- **Unknown** means that no data was found. It never means zero.

Export the report as PDF or HTML. You can also ask questions about it. The answers use only its checked findings, in at most three sentences. ForemanFlow does not forecast and does not advise on investing, borrowing or hiring. It offers a new run only when changed figures or peers can answer the question.

## Updates

The app looks for a new version once a day and shows a red mark. You choose **Update now**, **Tonight when I close ForemanFlow** or **Skip this version**. It never updates during a run. If a new version does not start, the app goes back to the one before and says so.

## Your data

**Settings, Your data** shows the folder and its size. There you can export everything, delete one company, or delete everything. Uninstalling keeps your companies, runs and keys, unless you tick the box.

## When something goes wrong

**Help** in the app answers common questions. **Settings, Repair** checks every part and fetches damaged ones again, without touching your data. If this does not help, use **Help, Create a problem report**.

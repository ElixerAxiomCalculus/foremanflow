import { api, ask, sendFile } from "@/api/client";
import company from "./synthetic/company.json";
import leaflet from "./synthetic/synthetic-leaflet.pdf?url";
import leaflet5 from "./synthetic/synthetic-leaflet-05.pdf?url";
import leaflet9 from "./synthetic/synthetic-leaflet-09.pdf?url";
import panel from "./synthetic/synthetic-panel.csv?url";

const GROUP = "Synthetic bearing example";
const NAME = "Testbed Synthetic Bearings Pvt Ltd";
const FILES = [
  { url: panel, name: "synthetic-panel.csv", type: "text/csv", kind: "panel_template", firm: "" },
  { url: leaflet, name: "synthetic-leaflet.pdf", type: "application/pdf", kind: "investor_presentation", firm: "Synthetic Firm 03" },
  { url: leaflet5, name: "synthetic-leaflet-05.pdf", type: "application/pdf", kind: "investor_presentation", firm: "Synthetic Firm 05" },
  { url: leaflet9, name: "synthetic-leaflet-09.pdf", type: "application/pdf", kind: "investor_presentation", firm: "Synthetic Firm 09" },
];

/** Puts the synthetic company and its files into the service, once. */
export async function loadDemo(): Promise<string> {
  const { group_id } = await ask(api.POST("/peer-groups", { body: { name: GROUP, synthetic: true } }));
  const { imports } = await ask(api.GET("/imports", { params: { query: { limit: 200 } } }));
  for (const { url, name, type, kind, firm } of FILES) {
    if (imports.some((i) => i.group_id === group_id && i.kind === kind && (i.firm ?? "") === firm && i.status !== "failed")) continue;
    const body = await (await fetch(url)).blob();
    await sendFile(new File([body], name, { type }), { kind, firm, group_id });
  }
  const { companies } = await ask(api.GET("/companies", { params: { query: { limit: 200 } } }));
  const old = companies.find((c) => c.synthetic && c.name === NAME);
  if (old) return old.company_id;
  return (await ask(api.POST("/companies", { body: { ...company, stage: "operating", synthetic: true, group_id } as never }))).company_id;
}

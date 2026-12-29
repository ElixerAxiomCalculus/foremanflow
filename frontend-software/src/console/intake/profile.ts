import type { Schemas } from "@/api/client";

export type Company = Schemas["CompanyIn"];
export type Field = Schemas["FormField"];
export type Form = Schemas["IntakeForm"];
export type Stage = Company["stage"];
type Figure = Schemas["Figure-Input"];
export type Values = Record<string, string>;

/** Lists that the service keeps but its form does not ask for. */
export const EXTRA: Field[] = [
  { id: "sites", label: "Sites", kind: "list", unit: null, options: [], signed: false, only: null },
];
const TOP_LISTS = ["products", "processes", "markets", "sites"] as const;
const isList = (id: string): id is (typeof TOP_LISTS)[number] => (TOP_LISTS as readonly string[]).includes(id);

export const SCALES = ["", "thousand", "lakh", "crore", "million", "billion"];
export const CURRENCIES = ["INR", "USD", "EUR", "JPY", "SEK", "GBP"];

export const formFields = (form: Form): Field[] => [...form.groups.flatMap((g) => g.fields), ...EXTRA];

/** The newest saved version in the shape in which it is sent back. */
export function toDraft(saved: Schemas["CompanyProfile"], companyId: string): Company {
  const { name, stage, products, processes, markets, sites, attributes, figures, technology, synthetic, group_id } = saved;
  return { company_id: companyId, name, stage, products, processes, markets, sites, attributes, figures, technology, synthetic, group_id };
}

/** A seller of software or services is not asked about machines, units and steel. */
export const sellsServices = (company: Company) => company.attributes?.business === "services";
export const fits = (field: Field, services: boolean) => !(field.only === "goods" && services);

const figureOf = (company: Company, id: string, period: string) => company.figures?.find((f) => f.field_id === id && f.period === period);
const everFigure = (company: Company, id: string) => company.figures?.some((f) => f.field_id === id) ?? false;

export function periodsOf(company: Company): string[] {
  return [...new Set(company.figures?.map((f) => f.period))].sort().reverse();
}
export function moneyUnitOf(company: Company): string {
  return company.figures?.find((f) => CURRENCIES.includes(f.unit.split(" ")[0]))?.unit ?? "INR crore";
}

/** Text of each form field for one year. */
export function valuesOf(company: Company, fields: Field[], period: string): Values {
  return Object.fromEntries(
    fields.map(({ id, kind }) => {
      if (id === "name" || id === "stage") return [id, company[id]];
      if (isList(id)) return [id, (company[id] ?? []).join(", ")];
      const figure = figureOf(company, id, period);
      if (figure) return [id, String(figure.value)];
      const value = everFigure(company, id) ? null : company.attributes?.[id];
      if (value == null) return [id, ""];
      return [id, kind === "flag" ? (value ? "yes" : "no") : String(value)];
    }),
  );
}

/** Takes thousands separators out; the digits stay as they were typed. */
export const digits = (text: string) => text.trim().replace(/,/g, "");

/** Why a text does not fit its field, or nothing. */
export function faultOf({ kind, signed }: Field, text: string): string | undefined {
  const t = text.trim();
  if (!t || !["money", "number", "percent"].includes(kind)) return undefined;
  if (!/^-?(\d+|\d{1,3}(,\d{2,3})+)(\.\d+)?$/.test(t)) return "write a number such as 43.43";
  const n = Number(digits(t));
  if (kind === "percent" && (n < 0 || n > 100)) return "must lie between 0 and 100";
  if (!signed && n < 0) return "cannot be negative";
  return undefined;
}

/** Puts the texts of one year back; figures of other years stay. */
export function withValues(company: Company, fields: Field[], period: string, unit: string, values: Values): Company {
  const next: Company = { ...company, attributes: { ...company.attributes }, figures: [...(company.figures ?? [])] };
  for (const field of fields) {
    const { id, kind } = field;
    const text = (values[id] ?? "").trim();
    if (id === "name") next.name = text;
    else if (id === "stage") next.stage = (text || "operating") as Stage;
    else if (isList(id)) next[id] = text.split(",").map((p) => p.trim()).filter(Boolean);
    else if (kind === "money" || everFigure(company, id)) {
      const old = figureOf(company, id, period);
      next.figures = next.figures!.filter((f) => f !== old);
      if (text) {
        const own = kind === "money" ? { unit, currency: unit.split(" ")[0] } : { unit: old?.unit ?? field.unit ?? "", currency: old?.currency ?? null };
        next.figures.push({ ...(old ?? newFigure(id, period, next.stage)), ...own, value: digits(text) });
      }
    } else if (!text) delete next.attributes![id];
    else if (kind === "flag") next.attributes![id] = text === "yes";
    else if (kind === "number" || kind === "percent") next.attributes![id] = Number(digits(text));
    else next.attributes![id] = text;
  }
  return next;
}

const newFigure = (field_id: string, period: string, stage: Stage): Figure => ({
  field_id,
  value: "",
  unit: "",
  period,
  status: stage === "plan_only" ? "plan" : "actual",
  audited: false,
});

/** Which fields hold a value in any year. */
export function filledFields(company: Company): Set<string> {
  const have = new Set(company.figures?.map((f) => f.field_id));
  for (const [id, value] of Object.entries(company.attributes ?? {})) if (value != null) have.add(id);
  if (company.name) have.add("name");
  for (const id of TOP_LISTS) if (company[id]?.length) have.add(id);
  return have;
}

export const missingFields = (company: Company, form: Form): string[] => {
  const have = filledFields(company);
  return (form.stages.find((s) => s.id === company.stage)?.required ?? []).filter((f) => !have.has(f));
};

/** Indian financial years end in March. */
export const lastYear = (today = new Date()) => `FY${today.getFullYear() - (today.getMonth() < 3 ? 1 : 0)}`;

const FINANCE = ["panel_template", "prowess", "capitaline"];
const TECHNOLOGY = ["annual_report", "investor_presentation", "datasheet", "papers", "company_page"];
const MARKET = ["news", "market_report", "price_series", "trade_data"];

/** Parts of the report that will probably be empty, each with the upload that helps. */
export function likelyEmpty(company: Company, form: Form, files: { kind: string; status: string; records: number }[], offline: boolean) {
  const has = (kinds: string[]) => files.some((f) => kinds.includes(f.kind) && (f.status === "stored" || f.records > 0));
  const out: { section: string; why: string }[] = [];
  if (missingFields(company, form).length) out.push({ section: "Position and cost gaps", why: "needed figures of the company are missing" });
  if (!has(FINANCE)) out.push({ section: "Peers", why: "no panel with figures of other firms is stored" });
  if (offline && !has(TECHNOLOGY)) out.push({ section: "Technology", why: "no report, datasheet or presentation is stored" });
  if (offline && !has(MARKET)) out.push({ section: "Market", why: "no dated news or market report is stored" });
  return out;
}

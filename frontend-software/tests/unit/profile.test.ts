import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { problemsOf } from "@/api/client";
import { type Company, faultOf, fits, type Form, formFields, lastYear, likelyEmpty, missingFields, valuesOf, withValues } from "@/console/intake/profile";

const read = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const form: Form = read("../fixtures/form.json");
const demo: Company = { ...read("../../src/console/synthetic/company.json"), stage: "operating", company_id: "a", synthetic: true };
const fields = formFields(form);
const sorted = (c: Company) => ({ ...c, figures: [...(c.figures ?? [])].sort((a, b) => (a.field_id + a.period < b.field_id + b.period ? -1 : 1)).map((f) => ({ field_id: f.field_id, value: String(f.value), unit: f.unit, period: f.period })) });

describe("company form", () => {
  it("sends every field again, unchanged, when nothing was edited", () => {
    const back = withValues(demo, fields, "FY2025", "INR crore", valuesOf(demo, fields, "FY2025"));
    expect(sorted(back)).toEqual(sorted(demo));
  });
  it("keeps the figures of other years", () => {
    const next = withValues(demo, fields, "FY2024", "INR crore", { ...valuesOf(demo, fields, "FY2024"), net_sales: "40.10" });
    expect(next.figures).toHaveLength(demo.figures!.length + 1);
    expect(next.figures!.find((f) => f.period === "FY2024")).toMatchObject({ field_id: "net_sales", value: "40.10", unit: "INR crore", status: "actual" });
  });
  it("puts each kind where the service wants it", () => {
    const empty: Company = { name: "A", stage: "plan_only", synthetic: true };
    const next = withValues(empty, fields, "FY2027", "USD million", { name: "A", stage: "plan_only", products: "ball bearings, rollers ", net_sales: "1,234.50", export_share: "12", listed: "no", certifications: "ISO 9001, IATF 16949" });
    expect(next.products).toEqual(["ball bearings", "rollers"]);
    expect(next.attributes).toEqual({ export_share: 12, listed: false, certifications: "ISO 9001, IATF 16949" });
    expect(next.figures).toEqual([{ field_id: "net_sales", value: "1234.50", unit: "USD million", currency: "USD", period: "FY2027", status: "plan", audited: false }]);
  });
  it("finds texts that are no numbers", () => {
    const of = (id: string) => fields.find((f) => f.id === id)!;
    expect(faultOf(of("net_sales"), "43 crore")).toMatch(/number/);
    expect(faultOf(of("net_sales"), "-3")).toMatch(/negative/);
    expect(faultOf(of("net_profit"), "-3")).toBeUndefined();
    expect(faultOf(of("export_share"), "101")).toMatch(/100/);
    expect(faultOf(of("net_sales"), "12,34,567.8")).toBeUndefined();
  });
  it("names what is missing and what will stay empty", () => {
    expect(missingFields(demo, form)).toEqual([]);
    expect(missingFields({ name: "A", stage: "operating", synthetic: false }, form)).toEqual(["products", "net_sales", "materials_cost", "employee_cost", "net_fixed_assets", "power_fuel"]);
    const panel = { kind: "panel_template", status: "ok", records: 1300 };
    expect(likelyEmpty(demo, form, [panel], true).map((s) => s.section)).toEqual(["Technology", "Market"]);
    expect(likelyEmpty(demo, form, [{ ...panel, records: 0, status: "partial" }], false).map((s) => s.section)).toEqual(["Peers"]);
  });
  it("hides factory fields from a seller of services", () => {
    const hidden = fields.filter((f) => !fits(f, true)).map((f) => f.id);
    for (const id of ["steel_share", "machine_age", "shifts", "units_sold", "rejection_rate"]) expect(hidden).toContain(id);
    expect(hidden).not.toContain("headcount");
    expect(fields.every((f) => fits(f, false))).toBe(true);
  });
  it("knows the last financial year", () => {
    expect(lastYear(new Date(2026, 1, 1))).toBe("FY2025");
    expect(lastYear(new Date(2026, 11, 1))).toBe("FY2026");
  });
});

it("reads every shape of error details", () => {
  const one = { field: "a", problem: "b" };
  expect(problemsOf([one])).toEqual([one]);
  expect(problemsOf({ findings: [one] })).toEqual([one]);
  expect(problemsOf({ fields: ["x"] })).toEqual([{ field: "x", problem: "is not known" }]);
  expect(problemsOf(null)).toEqual([]);
  expect(problemsOf({ status: "running" })).toEqual([]);
});

import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import releases from "@/content/releases.json";
import { parse } from "../../../scripts/releases.mjs";

it("matches CHANGELOG.md", () => {
  expect(releases).toEqual(parse(readFileSync(new URL("../../../CHANGELOG.md", import.meta.url), "utf8")));
});
it("reads versions, dates, groups and long lines", () => {
  const text = "# Changelog\n\nIntro\n\n## 1.1.0 - 2027-02-03\n\nTwo\nlines.\n\n### Fixed\n\n- One\n  goes on\n- Two\n\n## 1.0.0\n";
  expect(parse(text)).toEqual([
    { version: "1.1.0", date: "2027-02-03", summary: "Two lines.", added: [], changed: [], fixed: ["One goes on", "Two"] },
    { version: "1.0.0", date: null, summary: "", added: [], changed: [], fixed: [] },
  ]);
});
it("refuses a wrong group, version or date", () => {
  for (const text of ["## 1.0\n", "## 1.0.0 - soon\n", "## 1.0.0\n### News\n", "## 1.0.0\n- loose\n"]) expect(() => parse(text)).toThrow(/line \d/);
});

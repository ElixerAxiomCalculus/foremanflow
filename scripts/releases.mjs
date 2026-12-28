// Turns CHANGELOG.md into the data of the Logs page and of "What's new". With --check it only compares.
import { readFileSync, writeFileSync } from "node:fs";

const file = (path) => new URL(`../${path}`, import.meta.url);

export function parse(text) {
  const releases = [];
  let list = null;
  for (const [n, line] of text.split(/\r?\n/).entries()) {
    const version = line.match(/^## (\S+)(?: - (\S+))?\s*$/);
    const group = line.match(/^### (.+?)\s*$/);
    const wrong = (why) => new Error(`CHANGELOG.md, line ${n + 1}: ${why}`);
    if (version) {
      const [, name, date = null] = version;
      if (!/^\d+\.\d+\.\d+(-[\w.]+)?$/.test(name)) throw wrong(`"${name}" is not a version`);
      if (date && !/^\d{4}-\d{2}-\d{2}$/.test(date)) throw wrong(`"${date}" is not a date`);
      releases.push({ version: name, date, summary: "", added: [], changed: [], fixed: [] });
      list = null;
    } else if (!releases.length) continue;
    else if (group) {
      const key = group[1].toLowerCase();
      if (!["added", "changed", "fixed"].includes(key)) throw wrong(`"${group[1]}" is not Added, Changed or Fixed`);
      list = releases.at(-1)[key];
    } else if (line.startsWith("- ")) {
      if (!list) throw wrong("an entry stands outside Added, Changed and Fixed");
      list.push(line.slice(2).trim());
    } else if (line.trim()) {
      if (list?.length) list[list.length - 1] += ` ${line.trim()}`;
      else releases.at(-1).summary = `${releases.at(-1).summary} ${line.trim()}`.trim();
    }
  }
  return releases;
}

if (process.argv[1]?.endsWith("releases.mjs")) {
  const target = file("frontend-software/src/content/releases.json");
  const data = `${JSON.stringify(parse(readFileSync(file("CHANGELOG.md"), "utf8")), null, 2)}\n`;
  if (!process.argv.includes("--check")) writeFileSync(target, data);
  else if (readFileSync(target, "utf8").replaceAll("\r\n", "\n") !== data) {
    console.error("releases.json does not match CHANGELOG.md; run node scripts/releases.mjs");
    process.exit(1);
  }
}

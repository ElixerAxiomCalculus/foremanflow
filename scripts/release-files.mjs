// Makes latest.json, the checksums and the text of a release. Usage: node scripts/release-files.mjs <folder with ForemanFlow-Setup.exe and its .sig>
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { parse } from "./releases.mjs";

const REPO = "https://github.com/ElixerAxiomCalculus/foremanflow";
const NAME = "ForemanFlow-Setup.exe";
const folder = process.argv[2];
if (!folder || !existsSync(join(folder, `${NAME}.sig`))) throw new Error(`name the folder that holds ${NAME} and ${NAME}.sig`);
const text = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const { version } = JSON.parse(text("frontend-software/package.json"));
const releases = parse(text("CHANGELOG.md"));
const [entry] = releases;
if (entry?.version !== version) throw new Error(`the first entry of CHANGELOG.md is ${entry?.version}, the version is ${version}`);
if (!entry.date) throw new Error(`the entry ${version} in CHANGELOG.md has no date`);

const installer = readFileSync(join(folder, NAME));
const latest = {
  version,
  notes: entry.summary,
  pub_date: new Date().toISOString(),
  size: installer.length,
  releases: releases.slice(0, 10),
  platforms: { "windows-x86_64": { url: `${REPO}/releases/download/v${version}/${NAME}`, signature: readFileSync(join(folder, `${NAME}.sig`), "utf8").trim() } },
};
writeFileSync(join(folder, "latest.json"), `${JSON.stringify(latest, null, 2)}\n`);

const hash = (data) => createHash("sha256").update(data).digest("hex").toUpperCase();
const files = readdirSync(folder).filter((f) => [NAME, "latest.json", "components.json"].includes(f)).sort();
writeFileSync(join(folder, "SHA256SUMS.txt"), files.map((f) => `${hash(readFileSync(join(folder, f)))}  ${f}\n`).join(""));

const group = (title, list) => (list.length ? `### ${title}\n\n${list.map((l) => `- ${l}`).join("\n")}\n\n` : "");
const signed = process.argv.includes("--signed");
writeFileSync(
  join(folder, "notes.md"),
  `${entry.summary}\n\n${group("Added", entry.added)}${group("Changed", entry.changed)}${group("Fixed", entry.fixed)}### Check your download\n\n${signed ? "" : "The installer is not signed with a certificate for Windows yet, so Windows may show a blue warning. "}SHA-256 of \`${NAME}\`:\n\n\`${hash(installer)}\`\n`,
);
console.log(`${version}: ${(installer.length / 1e6).toFixed(1)} MB, ${files.join(", ")}`);

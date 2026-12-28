// One version for app, interface and service. Usage: node scripts/version.mjs <version>, or --check
import { existsSync, readFileSync, writeFileSync } from "node:fs";

const file = (path) => new URL(`../${path}`, import.meta.url);
const HOME = "frontend-software/package.json";
// Each place with the pattern around its version. The website is not in the public copy.
const PLACES = [
  [HOME, /("version": ")[^"]+/],
  ["frontend-software/src-tauri/Cargo.toml", /(\[package\]\nname = "foremanflow"\nversion = ")[^"]+/],
  ["frontend-software/src-tauri/Cargo.lock", /(name = "foremanflow"\nversion = ")[^"]+/],
  ["backend/app/version.py", /(\nVERSION = ")[^"]+/],
  ["frontend/package.json", /("version": ")[^"]+/],
  ["CITATION.cff", /(\nversion: )\S+/],
  ["public/CITATION.cff", /(\nversion: )\S+/],
  ["package-lock.json", /("frontend": \{\n\s+"name": "[^"]+",\n\s+"version": ")[^"]+/],
  ["package-lock.json", /("frontend-software": \{\n\s+"name": "[^"]+",\n\s+"version": ")[^"]+/],
];
const given = process.argv[2];
const read = (path) => readFileSync(file(path), "utf8").replaceAll("\r\n", "\n");
const version = given === "--check" ? JSON.parse(read(HOME)).version : given;
if (!/^\d+\.\d+\.\d+(-[\w.]+)?$/.test(version ?? "")) throw new Error("give a version such as 1.0.1");
let bad = 0;
for (const [path, pattern] of PLACES) {
  if (!existsSync(file(path))) continue;
  const text = read(path);
  if (!pattern.test(text)) throw new Error(`${path} has no version`);
  const next = text.replace(pattern, (_, before) => before + version);
  if (next === text) continue;
  if (given === "--check") console.error(`${path} has another version than ${version}`, bad++);
  else writeFileSync(file(path), next);
}
process.exit(bad ? 1 : 0);

// Makes THIRD_PARTY_NOTICES.md and THIRD_PARTY_LICENSES.txt from the lock files. Needs the installed packages of all three languages.
// Usage: node scripts/notices.mjs [--check] [--components <file for a CycloneDX list>]
import { execFileSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const at = (path) => join(root, path);
const read = (path) => readFileSync(path, "utf8").replaceAll("\r\n", "\n");
const order = (a, b) => (a.name.toLowerCase() < b.name.toLowerCase() ? -1 : a.name.toLowerCase() > b.name.toLowerCase() ? 1 : a.version < b.version ? -1 : 1);

/** Different spellings of the same licence. */
const SAME = [
  [/^(the )?mit( license)?( \(mit\))?$/i, "MIT"],
  [/^apache[ ,-]*(software )?(license)?[ ,]*(version )?v?(2(\.0)?)?( license)?$/i, "Apache-2.0"],
  [/^(isc|isc license.*)$/i, "ISC"],
  [/^mozilla public license 2\.0.*$/i, "MPL-2.0"],
  [/^lgpl$/i, "LGPL"],
  [/^(2-clause bsd)$/i, "BSD-2-Clause"],
  [/^(psf|psfl)$/i, "PSF-2.0"],
];
const spelled = (text) => SAME.find(([p]) => p.test(text.trim()))?.[1] ?? text.trim();
// Packages that state no licence in a short form; read by hand in their files.
const BY_HAND = { matplotlib: "PSF-2.0 (matplotlib)", scipy: "BSD-3-Clause", "webgl-constants": "MIT" };
const FREE = /\b(MIT|MIT-0|MIT-CMU|0BSD|BSD(-\d-Clause)?|Apache-2\.0|ISC|PSF-2\.0|Python-2\.0|CNRI-Python|Zlib|Unlicense|CC0-1\.0|BlueOak-1\.0\.0|Unicode-3\.0|BSL-1\.0|HPND)\b/;
const ASKS = {
  "MPL-2.0": "Changes to files of this package must be published under the MPL. ForemanFlow uses it unchanged.",
  LGPL: "It must stay possible to replace the library. ForemanFlow fetches it unchanged as a separate Python package, which can be replaced.",
  "OFL-1.1": "Fonts. They may be used and shipped freely, but not sold by themselves, and changed fonts need another name.",
  "CC-BY-4.0": "The author must be named. Only used while building.",
};
const asks = (licence) => Object.keys(ASKS).filter((key) => licence.includes(key) && !(licence.includes(" OR ") && !licence.includes(" AND ") && FREE.test(licence)));

function python() {
  const code = `
import json, re, tomllib, importlib.metadata as m
lock = tomllib.load(open(r"${at("backend/uv.lock")}", "rb"))["package"]
rows = {p["name"]: p for p in lock}
seen, todo = set(), [("foremanflow-backend", True)]
models = set()
def walk(names, into):
    todo = list(names)
    while todo:
        n = todo.pop()
        if n in into: continue
        into.add(n)
        p = rows[n]
        todo += [d["name"] for d in p.get("dependencies", [])]
        for extra in p.get("optional-dependencies", {}).values(): todo += [d["name"] for d in extra]
top = rows["foremanflow-backend"]
base = set(); walk([d["name"] for d in top["dependencies"]], base)
small = set(); walk([d["name"] for d in top["dev-dependencies"]["models"]], small)
out = []
for n, p in rows.items():
    if n == "foremanflow-backend": continue
    try: d = m.distribution(n).metadata
    except m.PackageNotFoundError: raise SystemExit(n + " is not installed; run uv sync in backend")
    short = next((x for x in (d.get("License") or "").splitlines() if x.strip()), "")
    kinds = " AND ".join(c.split(" :: ")[-1] for c in d.get_all("Classifier", []) if c.startswith("License ::") and c.count("::") > 1)
    text = d.get("License-Expression") or (short if 0 < len(short) < 60 and "====" not in short and "Copyright" not in short and "agreement" not in short else kinds)
    part = "Basic" if n in base else "Full" if n in small else "Development"
    out.append(dict(name=n, version=p["version"], licence=text, part=part))
print(json.dumps(out))`;
  const exe = [at("backend/.venv/Scripts/python.exe"), at("backend/.venv/bin/python")].find(existsSync);
  return JSON.parse(execFileSync(exe, ["-I", "-X", "utf8", "-c", code], { encoding: "utf8", maxBuffer: 1e8 })).map((p) => ({ ...p, licence: BY_HAND[p.name] ?? spelled(p.licence) })).sort(order);
}

function javascript() {
  const lock = JSON.parse(read(at("package-lock.json"))).packages;
  const found = new Map();
  const place = (from, name) => {
    for (let at = from; ; at = at.includes("/node_modules/") ? at.slice(0, at.lastIndexOf("/node_modules/")) : "") {
      const path = `${at ? `${at}/` : ""}node_modules/${name}`;
      if (lock[path] && !lock[path].link) return path;
      if (!at) return null;
    }
  };
  const walk = (from, names, part) => {
    for (const name of names) {
      const path = place(from, name);
      if (!path || found.has(path)) continue;
      const p = lock[path];
      found.set(path, { name, version: p.version, licence: BY_HAND[name] ?? spelled(p.license ?? ""), part, folder: at(path) });
      walk(path, Object.keys({ ...p.dependencies, ...p.optionalDependencies, ...p.peerDependencies }), part);
    }
  };
  const own = lock["frontend-software"];
  walk("frontend-software", Object.keys(own.dependencies), "App");
  walk("frontend-software", Object.keys(own.devDependencies), "Development");
  return [...found.values()].sort(order);
}

function rust() {
  const meta = JSON.parse(execFileSync("cargo", ["metadata", "--format-version", "1", "--locked", "--filter-platform", "x86_64-pc-windows-msvc"], { cwd: at("frontend-software/src-tauri"), encoding: "utf8", maxBuffer: 1e9 }));
  const nodes = new Map(meta.resolve.nodes.map((n) => [n.id, n]));
  const shipped = new Set();
  const walk = (id) => {
    if (shipped.has(id)) return;
    shipped.add(id);
    for (const d of nodes.get(id).deps) if (d.dep_kinds.some((k) => k.kind === null)) walk(d.pkg);
  };
  walk(meta.resolve.root);
  return meta.packages
    .filter((p) => p.id !== meta.resolve.root && nodes.has(p.id))
    .map((p) => ({ name: p.name, version: p.version, licence: (p.license ?? "").replaceAll("/", " OR ").replace(/\s+/g, " "), part: shipped.has(p.id) ? "App" : "Build", folder: dirname(p.manifest_path) }))
    .sort(order);
}

const models = () => {
  const yaml = read(at("backend/config/models.yaml"));
  const licences = JSON.parse(read(at("scripts/licences/models.json")));
  const names = [...yaml.matchAll(/name: ([\w.-]+\/[\w.-]+)(?:,|\n)[^\n]*?(?:revision: (\w{40}))?/g)].map((m) => m[1]);
  return names.map((name) => {
    if (!licences[name]) throw new Error(`the licence of the model ${name} is missing in scripts/licences/models.json`);
    const revision = yaml.slice(yaml.indexOf(name)).match(/revision: (\w{40})/)[1];
    return { name, version: revision.slice(0, 12), licence: licences[name] };
  });
};

const parts = { Python: python(), JavaScript: javascript(), Rust: rust() };
const unknown = Object.values(parts).flat().filter((p) => !FREE.test(p.licence) && !asks(p.licence).length);
if (unknown.length) throw new Error(`these licences need a decision: ${unknown.map((p) => `${p.name} (${p.licence || "none stated"})`).join(", ")}`);

const table = (rows, last) => `| Package | Version | Licence |${last ? ` ${last} |` : ""}\n| --- | --- | --- |${last ? " --- |" : ""}\n${rows.map((p) => `| ${p.name} | ${p.version} | ${p.licence} |${last ? ` ${p.part} |` : ""}`).join("\n")}`;
const special = Object.keys(ASKS).map((key) => [key, Object.values(parts).flat().filter((p) => asks(p.licence).includes(key))]).filter(([, list]) => list.length);
const uv = read(at("frontend-software/scripts/app/uv.mjs")).match(/VERSION = "([^"]+)"/)[1];

const notices = `# Third-party notices

ForemanFlow is published under the MIT licence. It uses the works below, which keep their own licences. A script makes this file from the lock files: \`node scripts/notices.mjs\`.

This product includes software developed by UncleCode (https://x.com/unclecode) as part of the Crawl4AI project (https://github.com/unclecode/crawl4ai).

## Licences that ask for more

| Licence | What it asks | Packages |
| --- | --- | --- |
${special.map(([key, list]) => `| ${key} | ${ASKS[key]} | ${[...new Set(list.map((p) => p.name))].join(", ")} |`).join("\n")}

All other packages have permissive licences, which ask to keep their notices.

## In the installer

The texts of these licences are in \`THIRD_PARTY_LICENSES.txt\`, which the installer also carries. Beside the packages below it holds uv ${uv} by Astral (MIT or Apache-2.0).

### Rust

${table(parts.Rust.filter((p) => p.part === "App"))}

### JavaScript and fonts

${table(parts.JavaScript.filter((p) => p.part === "App"))}

## Fetched at the first start

The app fetches these from their own publishers. They are not part of the installer. Each Python package brings its licence in its own folder.

### Python

Python 3.12 has the PSF licence. *Full* marks packages that only the sizes Full and Full with Qwen need.

${table(parts.Python.filter((p) => p.part !== "Development"), "Size")}

### Models

${table(models())}
| qwen3:8b | through Ollama | Apache-2.0 |

[Ollama](https://github.com/ollama/ollama) has the MIT licence. Its own installer is fetched only when you agree.

## Only for development

### Python

${table(parts.Python.filter((p) => p.part === "Development"))}

### JavaScript

${table(parts.JavaScript.filter((p) => p.part === "Development"))}

### Rust

${table(parts.Rust.filter((p) => p.part === "Build"))}

## Data is not covered

The MIT licence of ForemanFlow covers its code. It does not cover data that the app fetches for you. That data belongs to its sources and has their terms:

| Source | Terms |
| --- | --- |
| SEC EDGAR | US government data, free to reuse |
| OpenAlex | CC0 |
| GLEIF | CC0 |
| World Bank | CC BY 4.0: name the World Bank as the source |
| GDELT | Free to use when GDELT is named |
| EPO Open Patent Services | Terms of the European Patent Office, with a limit of free use |
| UN Comtrade | Terms of UN Comtrade; its data must not be passed on |

Files that you add yourself, such as reports or exports of a paid database, keep the terms of their owner.
`;

/** Every different licence text once, with the packages that carry it. */
function texts() {
  const seen = new Map();
  const add = (text, name) => {
    const key = text.replace(/\s+/g, " ").trim();
    if (!seen.has(key)) seen.set(key, { text: text.trim(), names: [] });
    seen.get(key).names.push(name);
  };
  add(read(at("scripts/licences/uv.txt")), `uv ${uv}`);
  const without = [];
  for (const p of [...parts.Rust, ...parts.JavaScript].filter((p) => p.part === "App")) {
    const files = existsSync(p.folder) ? readdirSync(p.folder, { withFileTypes: true }).filter((f) => f.isFile() && /^(licen[cs]e|copying|notice|unlicense)/i.test(f.name)).map((f) => f.name).sort() : [];
    for (const f of files) add(read(join(p.folder, f)), `${p.name} ${p.version}`);
    if (!files.length) without.push(`${p.name} ${p.version}: ${p.licence}`);
  }
  const line = "=".repeat(80);
  const list = [...seen.values()].map(({ text, names }) => `${line}\n${[...new Set(names)].join(", ")}\n${line}\n\n${text}\n`).join("\n");
  return `Licence texts of the works in the ForemanFlow installer.\nMade by scripts/notices.mjs.\n\n${list}\n${line}\nThese packages state their licence but carry no text of it\n${line}\n\n${without.join("\n")}\n`;
}

const files = { "THIRD_PARTY_NOTICES.md": notices, "THIRD_PARTY_LICENSES.txt": texts() };
let bad = 0;
for (const [name, text] of Object.entries(files)) {
  if (!process.argv.includes("--check")) writeFileSync(at(name), text);
  else if (!existsSync(at(name)) || read(at(name)) !== text.replaceAll("\r\n", "\n")) console.error(`${name} is out of date; run node scripts/notices.mjs`, bad++);
}
const list = process.argv.indexOf("--components");
if (list > 0) {
  const kinds = { Python: "pypi", JavaScript: "npm", Rust: "cargo" };
  const components = Object.entries(parts).flatMap(([kind, rows]) =>
    rows.filter((p) => !["Development", "Build"].includes(p.part)).map((p) => ({ type: "library", name: p.name, version: p.version, licenses: [{ license: { name: p.licence } }], purl: `pkg:${kinds[kind]}/${p.name.replace("@", "%40")}@${p.version}` })),
  );
  components.push({ type: "application", name: "uv", version: uv, licenses: [{ license: { name: "MIT OR Apache-2.0" } }] });
  for (const m of models()) components.push({ type: "machine-learning-model", name: m.name, version: m.version, licenses: [{ license: { name: m.licence } }] });
  const version = JSON.parse(read(at("frontend-software/package.json"))).version;
  writeFileSync(process.argv[list + 1], `${JSON.stringify({ bomFormat: "CycloneDX", specVersion: "1.6", version: 1, metadata: { component: { type: "application", name: "ForemanFlow", version } }, components }, null, 1)}\n`);
}
process.exit(bad ? 1 : 0);

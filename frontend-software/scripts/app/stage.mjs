// Collects what the installer ships beside the app: the code of the service and uv. Nothing else of the backend folder is taken.
import { cpSync, mkdirSync, rmSync } from "node:fs";
import { basename } from "node:path";
import { fileURLToPath } from "node:url";
import "./uv.mjs";

const at = (path) => fileURLToPath(new URL(path, import.meta.url));
const stage = at("../../src-tauri/stage/");
rmSync(stage, { recursive: true, force: true });
mkdirSync(`${stage}backend`, { recursive: true });
const wanted = (path) => !["__pycache__", ".env"].includes(basename(path));
for (const part of ["app", "config", "prompts", "pyproject.toml", "uv.lock"]) cpSync(at(`../../../backend/${part}`), `${stage}backend/${part}`, { recursive: true, filter: wanted });
console.log("the service is staged");

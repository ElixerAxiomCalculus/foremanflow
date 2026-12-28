// Writes the API types from the backend code; no server has to run.
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import openapiTS, { astToString } from "openapi-typescript";

const code = "import json; from app.main import create_app; print(json.dumps(create_app().openapi()))";
const cwd = fileURLToPath(new URL("../../backend", import.meta.url));
const text = execFileSync("uv", ["run", "--frozen", "python", "-W", "ignore", "-c", code], { cwd, encoding: "utf8", maxBuffer: 1e8 });
const types = astToString(await openapiTS(JSON.parse(text.trim().split("\n").at(-1))));
writeFileSync(new URL("../src/api/schema.d.ts", import.meta.url), types);
console.log("types written");

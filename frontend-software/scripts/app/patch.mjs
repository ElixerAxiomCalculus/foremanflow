// Turns the staged service into a test version. Only update.mjs uses it; a release never does.
import { appendFileSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const stage = fileURLToPath(new URL("../../src-tauri/stage/backend/", import.meta.url));
const [version, ...changes] = process.argv.slice(2);
const file = `${stage}app/version.py`;
writeFileSync(file, readFileSync(file, "utf8").replace(/VERSION = "[^"]+"/, `VERSION = "${version}"`));
if (changes.includes("lock")) appendFileSync(`${stage}uv.lock`, "\n# test: another set of packages\n");
if (changes.includes("database")) appendFileSync(`${stage}app/repository/db/migrations.py`, '\n\ndef _test_step(db: sqlite3.Connection) -> None:\n    db.execute("CREATE TABLE test_note (t TEXT)")\n\n\nSTEPS[latest(STEPS) + 1] = _test_step\n');
if (changes.includes("broken")) writeFileSync(`${stage}app/main.py`, 'raise SystemExit("broken on purpose")\n');

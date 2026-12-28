// Fetches the pinned official uv program into src-tauri/bin and checks it.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const VERSION = "0.14.0";
const SHA256 = "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f";
const folder = fileURLToPath(new URL("../../src-tauri/bin/", import.meta.url));
const stamp = join(folder, "uv.version");
const ready = existsSync(join(folder, "uv.exe")) && existsSync(stamp) && readFileSync(stamp, "utf8") === `${VERSION} ${SHA256}`;
if (!ready) {
  const url = `https://github.com/astral-sh/uv/releases/download/${VERSION}/uv-x86_64-pc-windows-msvc.zip`;
  const reply = await fetch(url);
  if (!reply.ok) throw new Error(`${url} answered ${reply.status}`);
  const zip = Buffer.from(await reply.arrayBuffer());
  const found = createHash("sha256").update(zip).digest("hex");
  if (found !== SHA256) throw new Error(`uv has the checksum ${found}, but ${SHA256} is pinned`);
  mkdirSync(folder, { recursive: true });
  const spare = mkdtempSync(join(folder, "new-"));
  writeFileSync(join(spare, "uv.zip"), zip);
  execFileSync(join(process.env.SYSTEMROOT, "System32", "tar.exe"), ["-xf", "uv.zip", "uv.exe"], { cwd: spare });
  renameSync(join(spare, "uv.exe"), join(folder, "uv.exe"));
  rmSync(spare, { recursive: true });
  writeFileSync(stamp, `${VERSION} ${SHA256}`);
  console.log(`uv ${VERSION} is ready`);
}

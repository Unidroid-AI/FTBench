// Every internal link, asset and #fragment in dist/ must exist. No network.
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const DIST = fileURLToPath(new URL("../dist/", import.meta.url));
const BASE = "/FTBench/";
const ORIGIN = "https://unidroid-ai.github.io";

const files = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? files(join(dir, e.name)) : [join(dir, e.name)]));
const pages = files(DIST).filter((f) => f.endsWith(".html"));
const idCache = new Map();
const ids = (file) => {
  if (!idCache.has(file)) idCache.set(file, new Set([...readFileSync(file, "utf8").matchAll(/\sid="([^"]+)"/g)].map((m) => m[1])));
  return idCache.get(file);
};

const problems = [];
let checked = 0;
for (const page of pages) {
  const path = BASE + page.slice(DIST.length).replace(/index\.html$/, "");
  for (const [, raw] of readFileSync(page, "utf8").matchAll(/\s(?:href|src|content)="((?:\/|#(?![0-9A-F]{6}")|https:\/\/unidroid-ai\.github\.io\/)[^"]*)"/g)) {
    const url = new URL(raw.replaceAll("&amp;", "&"), ORIGIN + path);
    if (url.origin !== ORIGIN) continue;
    checked += 1;
    if (!url.pathname.startsWith(BASE)) { problems.push(`${path}: ${raw} is outside ${BASE}`); continue; }
    let target = resolve(DIST, decodeURIComponent(url.pathname.slice(BASE.length)));
    if (existsSync(target) && statSync(target).isDirectory()) target = join(target, "index.html");
    if (!existsSync(target)) problems.push(`${path}: ${raw} does not exist`);
    else if (url.hash.length > 1 && target.endsWith(".html") && !ids(target).has(decodeURIComponent(url.hash.slice(1)))) problems.push(`${path}: ${raw} has no such section`);
  }
}
if (problems.length) { console.error([...new Set(problems)].join("\n")); process.exit(1); }
console.log(`links ok: ${checked} in ${pages.length} pages`);

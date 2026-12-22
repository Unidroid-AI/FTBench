// Lighthouse on the built site: every category must reach the budget in DESIGN.md. Uses the installed Chrome.
import { launch } from "chrome-launcher";
import lighthouse, { desktopConfig } from "lighthouse";
import { preview } from "astro";

const PAGES = ["", "leaderboard/", "benchmarks/tabletop-v1/", "methodology/", "docs/start/install/"];
const CATEGORIES = ["performance", "accessibility", "best-practices", "seo"];
const BUDGET = 0.95;

const server = await preview({ root: new URL("..", import.meta.url).pathname, logLevel: "error", server: { host: "127.0.0.1", port: 8793 } });
const chrome = await launch({ chromeFlags: ["--headless=new", ...(process.env.CI ? ["--no-sandbox"] : [])] });
let failed = false;
try {
  for (const [mode, config] of [["mobile", undefined], ["desktop", desktopConfig]]) for (const page of PAGES) {
    const run = await lighthouse(`http://127.0.0.1:${server.port}/FTBench/${page}`, { port: chrome.port, onlyCategories: CATEGORIES, logLevel: "silent" }, config);
    const scores = CATEGORIES.map((c) => run.lhr.categories[c].score);
    failed ||= scores.some((s) => s < BUDGET);
    console.log(`${mode.padEnd(8)}/${page.padEnd(26)}${CATEGORIES.map((c, i) => `${c} ${Math.round(scores[i] * 100)}`).join("  ")}`);
    for (const c of CATEGORIES) if (run.lhr.categories[c].score < 1) for (const ref of run.lhr.categories[c].auditRefs) {
      const audit = run.lhr.audits[ref.id];
      if (ref.weight > 0 && audit.score !== null && audit.score < 0.9) console.log(`    ${c}: ${audit.title} ${audit.displayValue ?? ""} ${(audit.details?.items ?? []).slice(0, 4).map((i) => i.node?.selector ?? i.url ?? "").join(" ")}`);
    }
  }
} finally {
  chrome.kill();
  await server.stop();
}
process.exit(failed ? 1 : 0);

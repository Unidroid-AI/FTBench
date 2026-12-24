// Lighthouse on the built site: every category must reach the budget in DESIGN.md. Uses the installed Chrome.
// Performance varies on shared CI machines, most of all for the first page after Chrome starts. So one load is not
// scored, and a page below the budget is measured twice more and judged by its median run.
import { launch } from "chrome-launcher";
import lighthouse, { desktopConfig } from "lighthouse";
import { preview } from "astro";

const PAGES = ["", "leaderboard/", "benchmarks/tabletop-v1/", "methodology/", "docs/start/install/"];
const CATEGORIES = ["performance", "accessibility", "best-practices", "seo"];
const BUDGET = 0.95;

const server = await preview({ root: new URL("..", import.meta.url).pathname, logLevel: "error", server: { host: "127.0.0.1", port: 8793 } });
const chrome = await launch({ chromeFlags: ["--headless=new", ...(process.env.CI ? ["--no-sandbox"] : [])] });
const measure = (page, config) => lighthouse(`http://127.0.0.1:${server.port}/FTBench/${page}`, { port: chrome.port, onlyCategories: CATEGORIES, logLevel: "silent" }, config);
const lowest = (run) => Math.min(...CATEGORIES.map((c) => run.lhr.categories[c].score));
let failed = false;
try {
  await measure(PAGES[0]);
  for (const [mode, config] of [["mobile", undefined], ["desktop", desktopConfig]]) for (const page of PAGES) {
    let run = await measure(page, config);
    if (lowest(run) < BUDGET) {
      const runs = [run, await measure(page, config), await measure(page, config)].sort((a, b) => lowest(a) - lowest(b));
      console.log(`below ${BUDGET * 100}, measured again: ${runs.map((r) => Math.round(lowest(r) * 100)).join(", ")}`);
      run = runs[1];
    }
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

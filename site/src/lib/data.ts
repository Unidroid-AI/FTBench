/** Typed view of src/generated/site.json, which scripts/export_site_data.py writes (npm run data). */
import raw from "../generated/site.json";

export type Role = "object" | "goal" | "other";
export interface Shape { name: string; label: string; z: number; role: Role; circle?: number[]; polygon?: number[][] }
export interface Task { id: string; instruction: string; family: string; tags: Record<string, string>; layout: Shape[] }
export interface Table { center: number[]; size: number[] }
export interface Tier { description: string; num_episodes: number; timeout_s: number; max_episode_steps: number | null; leaderboard: boolean }
/** Texts and measured numbers from src/suites/<suite>.json: what the pinned suite file does not hold. */
export interface Facts {
  lede: string; summary: string; robot: string; simulator: string;
  floor: number;
  scenes: Record<string, string>;
  run_minutes: Record<string, [number, number]>; run_gpu: string;
  hero_task: number; feature_task: number; feature_text: string; example_tasks: number[];
}
export interface Suite {
  id: string; title: string; description: string; robot: string; scorer: string; suite_sha256: string; default_tier: string;
  verify_tolerance: number;
  facts: Facts;
  bundle: { benchmark_id: string; sha256: string; size_bytes: number };
  sandbox: { image: string; image_gb: number };
  evaluator: { repo: string; commit: string };
  task: { repo: string; commit: string };
  eval_config: { max_episode_steps: number; max_episode_time_s: number };
  tiers: Record<string, Tier>;
  table: Table | null;
  tasks: Task[];
}
export interface Level { episodes: number; successes: number; rate: number; low: number; high: number }
export interface Row {
  slug: string; rank: number; name: string; organization: string; submitted: string;
  links: { paper?: string; code?: string };
  verified: { by: string; date: string; score: number; run_sha256: string } | null;
  score: number[]; success: number[]; episodes: number; successes: number;
  axes: Record<string, Record<string, Level>>;
  policy_digest: string; policy_image: string; tier: string; gpu: string; driver: string; ftbench: string; elapsed_s: number;
}
/** Two made-up policies, compared by the same code as `ftbench compare`. Intervals are [estimate, low, high]. */
export interface Example {
  suite: string; tier: string; a: number[]; b: number[]; delta: number[];
  episodes: { both: number; only_a: number; only_b: number; neither: number };
}
interface SiteData {
  sample: boolean; version: string;
  example: Example; suites: Suite[]; leaderboard: Record<string, Row[]>;
}

export const data = raw as unknown as SiteData;
/** The newest suite: the one the home page and the guides talk about. */
export const flagship = data.suites[data.suites.length - 1];
export const GITHUB = "https://github.com/Unidroid-AI/FTBench";

const base = import.meta.env.BASE_URL.replace(/\/$/, "");
/** The pages in the header, in order. */
export const NAV: [string, string][] = [
  ["benchmarks/", "Benchmarks"],
  ["leaderboard/", "Leaderboard"],
  ["docs/", "Docs"],
  ["methodology/", "Methodology"],
];
/** A link inside the site: href("leaderboard/") -> /FTBench/leaderboard/. */
export const href = (path = "") => `${base}/${path}`;

export const words = (slug: string) => slug.replaceAll("_", " ");
export const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
export const percent = (x: number) => `${Math.round(x * 100)}%`;
export const short = (digest: string) => digest.replace(/^.*sha256:/, "").slice(0, 12);
export const taskNumber = (task: Task) => Number(task.id.split("__")[0]);
export const taskHref = (suite: Suite, task: Task) => href(`benchmarks/${suite.id}/tasks/${taskNumber(task)}/`);
export const findTask = (suite: Suite, number: number) => {
  const task = suite.tasks.find((t) => taskNumber(t) === number);
  if (!task) throw new Error(`src/suites/${suite.id}.json names task ${number}, which the suite does not have`);
  return task;
};
/** "2026-12-20" -> "20 Dec 2026". */
export const day = (date: string) => new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(`${date}T00:00:00Z`));

const ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
const TENS = ["", "ten", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"];
/** Small and round numbers as words, for headlines: 60 -> "sixty", 64 -> "64". */
export const spoken = (n: number) => ONES[n] || (n % 10 === 0 && n > 0 && n < 100 ? TENS[n / 10] : String(n));

/** Values of a task property with their counts, most frequent first. */
export function tally(tasks: Task[], pick: (task: Task) => string): [string, number][] {
  const counts = new Map<string, number>();
  for (const task of tasks) counts.set(pick(task), (counts.get(pick(task)) ?? 0) + 1);
  return [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}
export function boardTier(suite: Suite): [string, Tier] {
  const tier = Object.entries(suite.tiers).find(([, t]) => t.leaderboard);
  if (!tier) throw new Error(`${suite.id} has no leaderboard tier`);
  return tier;
}

/** Task tags in plain words. Scenes are named per suite. */
const LEVELS: Record<string, string> = {
  "skill:container": "Container", "skill:place_on": "Place on", "skill:other": "Other",
  "horizon:single": "One thing", "horizon:multi": "Two things", "horizon:many": "Three or more",
  "clutter:sparse": "Sparse", "clutter:medium": "Medium", "clutter:dense": "Dense",
};
export const levelName = (suite: Suite, axis: string, level: string) =>
  (axis === "scene" ? suite.facts.scenes[level] : LEVELS[`${axis}:${level}`]) ?? capital(words(level));

/** The levels of an axis in a fixed order (one thing, two, three or more), then any others. */
export function levelsOf(row: Row, axis: string): [string, Level][] {
  const order = Object.keys(LEVELS), place = (level: string) => (order.indexOf(`${axis}:${level}`) + 1 || order.length + 1);
  return Object.entries(row.axes[axis]).sort((a, b) => place(a[0]) - place(b[0]));
}

/** "jug", "jug", "cup" -> "jug (2), cup". */
export function objectNames(task: Task, role: Role): string {
  const counts = new Map<string, number>();
  for (const s of task.layout) if (s.role === role) counts.set(s.label, (counts.get(s.label) ?? 0) + 1);
  return [...counts].map(([name, n]) => (n > 1 ? `${name} (${n})` : name)).join(", ");
}
/** What the things to move are moved to, from or next to. */
export function goalWord(task: Task): string {
  const goals = task.layout.filter((s) => s.role === "goal");
  if (task.family === "Take out") return "Out of";
  if (task.family === "Stack") return "Onto";
  if (task.family === "Relative placement") return "Next to";
  if (task.family === "Reorient") return "Also on the table";
  return goals.every((s) => /\bplate\b/.test(s.label)) ? "Onto" : "Into";
}
/** "Lift a block" is done with any of the blocks. */
export const anyOne = (task: Task) =>
  task.layout.filter((s) => s.role === "object").length > 1 && (task.family === "Pick up" || /\bone\b/i.test(task.instruction));

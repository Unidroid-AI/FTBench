/** Typed view of src/generated/site.json, which scripts/export_site_data.py writes (npm run data). */
import raw from "../generated/site.json";

export type Role = "object" | "goal" | "other";
export interface Shape { name: string; z: number; role: Role; circle?: number[]; polygon?: number[][] }
export interface Task { id: string; instruction: string; family: string; tags: Record<string, string>; layout: Shape[] }
export interface Table { center: number[]; size: number[] }
export interface Tier { description: string; num_episodes: number; timeout_s: number; max_episode_steps: number | null; leaderboard: boolean }
export interface Suite {
  id: string; title: string; description: string; robot: string; scorer: string; suite_sha256: string; default_tier: string;
  bundle: { benchmark_id: string; sha256: string; size_bytes: number };
  sandbox: { image: string };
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
interface SiteData {
  sample: boolean; version: string; verify_tolerance: number;
  suites: Suite[]; leaderboard: Record<string, Row[]>;
}

export const data = raw as unknown as SiteData;
export const GITHUB = "https://github.com/Unidroid-AI/FTBench";

const base = import.meta.env.BASE_URL.replace(/\/$/, "");
/** A link inside the site: href("leaderboard/") -> /FTBench/leaderboard/. */
export const href = (path = "") => `${base}/${path}`;

export const words = (slug: string) => slug.replaceAll("_", " ");
export const percent = (x: number) => `${Math.round(x * 100)}%`;
export const short = (digest: string) => digest.replace(/^.*sha256:/, "").slice(0, 12);
export const taskNumber = (task: Task) => Number(task.id.split("__")[0]);

/** Values of a task property with their counts, most frequent first. */
export function tally(tasks: Task[], pick: (task: Task) => string): [string, number][] {
  const counts = new Map<string, number>();
  for (const task of tasks) counts.set(pick(task), (counts.get(pick(task)) ?? 0) + 1);
  return [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}
export const boardTier = (suite: Suite) => Object.entries(suite.tiers).find(([, t]) => t.leaderboard);

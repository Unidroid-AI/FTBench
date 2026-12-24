/** Social cards (1200x630), drawn at build time with the site's fonts. */
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import type { APIRoute } from "astro";
import satori from "satori";
import sharp from "sharp";
import { data } from "../../lib/data";

const cards: Record<string, [string, string]> = {
  home: ["Benchmark any robot policy.", "Isolated, reproducible Isaac Lab evaluation with a confidence interval on every score."],
  leaderboard: ["Leaderboard", "Robot policies ranked on pinned suites, with intervals and provenance."],
  benchmarks: ["Benchmarks", "Versioned, fully pinned robot manipulation suites."],
  methodology: ["Methodology", "What a score means, and how sure you can be of it."],
  submit: ["Submit a result", "One file, one pull request."],
  docs: ["Documentation", "Install, run your first evaluation, write a policy."],
  ...Object.fromEntries(data.suites.map((s) => [s.id, [s.title, `${s.tasks.length} language-conditioned manipulation tasks.`]])),
};
export const getStaticPaths = () => Object.keys(cards).map((card) => ({ params: { card } }));

const require = createRequire(import.meta.url);
const font = (name: string) => readFile(require.resolve(`@fontsource/${name}.woff`));
const box = (style: object, children: unknown) => ({ type: "div", props: { style: { display: "flex", ...style }, children } });

export const GET: APIRoute = async ({ params }) => {
  const [title, text] = cards[params.card!];
  const svg = await satori(
    box({ width: "100%", height: "100%", flexDirection: "column", justifyContent: "space-between", padding: 72, background: "#141311", color: "#B4ADA0", fontFamily: "Atkinson", borderBottom: "14px solid #E25B2A" }, [
      box({ alignItems: "baseline", gap: 16, fontSize: 30 }, [box({ fontFamily: "Fraunces", fontSize: 44, color: "#F3EFE6" }, "FTBench"), box({}, "by Unidroid")]),
      box({ flexDirection: "column", gap: 24 }, [box({ fontFamily: "Fraunces", fontSize: 92, lineHeight: 1.08, color: "#F3EFE6" }, title), box({ fontSize: 34, lineHeight: 1.4 }, text)]),
    ]) as never,
    {
      width: 1200, height: 630,
      fonts: [
        { name: "Fraunces", data: await font("fraunces/files/fraunces-latin-600-normal"), weight: 600, style: "normal" },
        { name: "Atkinson", data: await font("atkinson-hyperlegible-next/files/atkinson-hyperlegible-next-latin-400-normal"), weight: 400, style: "normal" },
      ],
    },
  );
  return new Response(new Uint8Array(await sharp(Buffer.from(svg)).png({ palette: true }).toBuffer()), { headers: { "Content-Type": "image/png" } });
};

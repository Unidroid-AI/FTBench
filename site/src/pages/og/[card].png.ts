/** Social cards (1200x630), drawn at build time with the site's fonts and the suite's own task diagrams. */
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import type { APIRoute } from "astro";
import satori from "satori";
import sharp from "sharp";
import { data, findTask, flagship, type Suite } from "../../lib/data";
import { diagram } from "../../lib/diagram";

interface Card { title: string; text: string; suite?: Suite; accent?: string }
const cards: Record<string, Card> = {
  home: { title: "Benchmark any robot policy.", accent: "any", text: `${flagship.tasks.length} tabletop tasks in Isaac Lab, scored with intervals` },
  leaderboard: { title: "Leaderboard", text: "Robot policies ranked on pinned suites, with intervals and provenance" },
  benchmarks: { title: "Benchmarks", text: "Versioned, fully pinned robot manipulation suites" },
  methodology: { title: "Methodology", text: "What a score means, and how sure you can be of it" },
  submit: { title: "Submit a result", text: "One file, one pull request" },
  docs: { title: "Documentation", text: "Install, run your first evaluation, write a policy" },
  ...Object.fromEntries(data.suites.map((s) => [s.id, { title: s.title, text: `${s.tasks.length} tabletop tasks, each given in one sentence`, suite: s }])),
};
export const getStaticPaths = () => Object.keys(cards).map((card) => ({ params: { card } }));

const require = createRequire(import.meta.url);
const font = (name: string) => readFile(require.resolve(`@fontsource/${name}.woff`));
const box = (style: object, children: unknown) => ({ type: "div", props: { style: { display: "flex", ...style }, children } });
const picture = (svg: string, width: number, height: number, style = {}) => ({ type: "img", props: { src: `data:image/svg+xml;base64,${Buffer.from(svg).toString("base64")}`, width, height, style: { flexShrink: 0, ...style } } });

export const GET: APIRoute = async ({ params }) => {
  const { title, text, accent, suite = flagship } = cards[params.card!];
  const { feature_task, hero_task, example_tasks } = suite.facts;
  const logo = await readFile("public/favicon.svg", "utf8");
  const tables = [hero_task, feature_task, example_tasks[1]].map((n) => picture(diagram(findTask(suite, n), suite.table!, { robot: false }), 470, 329));
  const svg = await satori(
    box({ position: "relative", boxSizing: "border-box", width: 1200, height: 630, flexDirection: "column", justifyContent: "space-between", padding: "48px 60px 50px", background: "#141311", fontFamily: "Atkinson" }, [
      box({ position: "absolute", left: -150, top: 0, gap: 24 }, tables),
      box({ position: "absolute", left: 0, top: 0, width: 1200, height: 630, backgroundImage: "linear-gradient(to bottom, rgba(20,19,17,0.1) 20%, rgba(20,19,17,1) 56%)" }, []),
      box({ position: "relative", alignSelf: "flex-start", alignItems: "center", gap: 14, background: "#141311", borderRadius: 10, padding: "12px 20px 12px 16px" }, [picture(logo, 36, 36), box({ fontFamily: "Fraunces", fontSize: 32, color: "#F3EFE6" }, "FTBench")]),
      box({ position: "relative", flexDirection: "column", gap: 18 }, [
        box({ fontFamily: "Fraunces", fontSize: 80, lineHeight: 1, letterSpacing: "-0.015em", color: "#F3EFE6", gap: 20 }, title.split(" ").map((word) => box(word === accent ? { fontStyle: "italic", color: "#EC7C4A" } : {}, word))),
        box({ fontSize: 32, color: "#F3EFE6" }, text),
      ]),
    ]) as never,
    {
      width: 1200, height: 630,
      fonts: [
        { name: "Fraunces", data: await font("fraunces/files/fraunces-latin-600-normal"), weight: 400, style: "normal" },
        { name: "Fraunces", data: await font("fraunces/files/fraunces-latin-600-italic"), weight: 400, style: "italic" },
        { name: "Atkinson", data: await font("atkinson-hyperlegible-next/files/atkinson-hyperlegible-next-latin-400-normal"), weight: 400, style: "normal" },
      ],
    },
  );
  return new Response(new Uint8Array(await sharp(Buffer.from(svg)).png({ palette: true }).toBuffer()), { headers: { "Content-Type": "image/png" } });
};

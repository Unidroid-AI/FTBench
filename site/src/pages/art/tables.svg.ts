/** The picture behind the last section of the home page: the suite's own tables, seen from above, in rows. */
import type { APIRoute } from "astro";
import { drawing } from "../../lib/diagram";
import { flagship as suite } from "../../lib/data";

const COLUMNS = 6, ROWS = 4, W = 116, H = 94;

export const GET: APIRoute = () => {
  const cells = suite.tasks.slice(0, COLUMNS * ROWS).map((task, i) =>
    `<g transform="translate(${(i % COLUMNS) * W + 8} ${Math.floor(i / COLUMNS) * H + 8})">${drawing(task, suite.table!)}</g>`);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${COLUMNS * W} ${ROWS * H + 8}"><rect width="100%" height="100%" fill="#1A1917"/>${cells.join("")}</svg>`;
  return new Response(svg, { headers: { "Content-Type": "image/svg+xml" } });
};

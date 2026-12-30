/**
 * A task's start layout seen from above, as an SVG string: pages, social cards and the closing picture share it.
 * One unit is 1 cm. The robot stands at the bottom edge, so its left is the reader's left.
 */
import type { Shape, Table, Task } from "./data";

interface Placed { shape: Shape; circle?: [number, number, number]; points: [number, number][]; box: Box; at: [number, number] }
interface Box { x0: number; y0: number; x1: number; y1: number }
export interface Options { labels?: boolean; robot?: boolean; title?: string; attrs?: string }

const COLOURS = {
  wood: "#D3AC7A", plank: "#B98F5D", robot: "#F3EFE6", ink: "#141311",
  object: ["#E25B2A", "#8F3410"], goal: ["#2B5487", "#1D3B61"], other: ["#A98558", "#7D5F3A"],
} as const;
const ROBOT = 8; // room below the table
const TEXT = 3.3;
const round = (n: number) => +n.toFixed(1);
const escape = (text: string) => text.replaceAll("&", "&amp;").replaceAll('"', "&quot;").replaceAll("<", "&lt;");

function place(task: Task, table: Table): Placed[] {
  const [cx, cy] = table.center, [depth, width] = table.size;
  const px = (y: number) => round((cy - y + width / 2) * 100);
  const py = (x: number) => round((cx + depth / 2 - x) * 100);
  return task.layout.map((shape) => {
    if (shape.circle) {
      const [x, y, r] = shape.circle, at: [number, number] = [px(y), py(x)], radius = round(r * 100);
      return { shape, circle: [...at, radius], points: [], at, box: { x0: at[0] - radius, x1: at[0] + radius, y0: at[1] - radius, y1: at[1] + radius } };
    }
    const points = (shape.polygon ?? []).map(([x, y]): [number, number] => [px(y), py(x)]);
    const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
    const box = { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
    return { shape, points, box, at: [(box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2] };
  });
}

const overlap = (a: Box, b: Box) => Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0)) * Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));
const inside = (a: Box, b: Box) => a.x0 >= b.x0 && a.x1 <= b.x1 && a.y0 >= b.y0 && a.y1 <= b.y1;

/** A free spot for every name: inside a container, or beside an object. Clutter is only named where there is room. */
function labels(placed: Placed[], W: number, H: number): string {
  const taken: Box[] = [], out: string[] = [];
  const goals = placed.filter((p) => p.shape.role === "goal");
  const others = placed.filter((p) => p.shape.role !== "goal");
  const put = (p: Placed, b: Box) => {
    taken.push(b);
    const onGoal = goals.some((g) => inside(b, g.box)), onSelf = p.shape.role !== "goal" && inside(b, p.box);
    const [fill, halo] = onGoal ? ["#FFFFFF", COLOURS.goal[0]] : [COLOURS.ink, onSelf ? COLOURS[p.shape.role][0] : COLOURS.wood];
    out.push(`<text x="${round((b.x0 + b.x1) / 2)}" y="${round(b.y1 - 0.9)}" fill="${fill}" stroke="${halo}">${escape(p.shape.label)}</text>`);
  };
  const add = (p: Placed, spots: Box[], optional: boolean) => {
    const cost = (b: Box) => {
      const under = goals.find((g) => overlap(b, g.box) > 0);
      const outside = b.x0 < 0.8 || b.x1 > W - 0.8 || b.y0 < 0.8 || b.y1 > H - 0.8 ? 1000 : 0;
      // A name inside a container says that the object is in it, so only its contents may have theirs there.
      const misplaced = under && (!inside(b, under.box) || !(p === under || inside(p.box, under.box))) ? 60 : 0;
      const shapes = others.reduce((sum, o) => sum + overlap(b, o.box), 0);
      return outside + misplaced + shapes * 3 + taken.reduce((sum, t) => sum + overlap(b, t), 0) * 12;
    };
    const best = spots.map((b, i) => ({ b, c: cost(b) + i * 0.4 })).sort((x, y) => x.c - y.c)[0];
    if (best.c <= (optional ? 6 : 900)) put(p, best.b);
  };
  const size = (p: Placed) => [p.shape.label.length * TEXT * 0.54 + 0.6, TEXT + 0.6];
  for (const p of goals) {
    const [w, h] = size(p), [x] = p.at, { x0, x1, y0, y1 } = p.box;
    const at = (cx: number, cy: number): Box => ({ x0: cx - w / 2, x1: cx + w / 2, y0: cy - h / 2, y1: cy + h / 2 });
    const rows = [0.5, 0.12, 0.88, 0.3, 0.7].map((f) => at(x, y0 + 1 + h / 2 + (y1 - y0 - h - 2) * f));
    const corners = [x0 + w / 2 + 1.5, x1 - w / 2 - 1.5].flatMap((cx) => [at(cx, y0 + h / 2 + 1.5), at(cx, y1 - h / 2 - 1.5)]);
    add(p, w + 2 < x1 - x0 && h + 1 < y1 - y0 ? [...rows, ...corners] : [at(x, y1 + h / 2 + 0.5), at(x, y0 - h / 2 - 0.5)], false);
  }
  for (const p of [...others].sort((a, b) => Number(a.shape.role === "other") - Number(b.shape.role === "other"))) {
    const [w, h] = size(p), [cx, cy] = p.at, { x0, x1, y0, y1 } = p.box, gap = 0.7;
    const spot = (left: number, top: number): Box => ({ x0: left, x1: left + w, y0: top, y1: top + h });
    const beside = [0, -3, 3].flatMap((dy) => [spot(x1 + gap, cy - h / 2 + dy), spot(x0 - gap - w, cy - h / 2 + dy)]);
    const onTable = (left: number) => Math.min(Math.max(left, 1), W - 1 - w);
    const above = [0, -5, 5].flatMap((dx) => [spot(onTable(cx - w / 2 + dx), y1 + 0.2), spot(onTable(cx - w / 2 + dx), y0 - h - 0.2)]);
    const within: Box[] = x1 - x0 > w + 4 && y1 - y0 > h + 4 ? [{ x0: cx - w / 2, x1: cx + w / 2, y0: cy - h / 2, y1: cy + h / 2 }] : [];
    if (within.length && !others.some((o) => o !== p && overlap(within[0], o.box) > 0) && !taken.some((t) => overlap(within[0], t) > 0) && !goals.some((g) => overlap(within[0], g.box) > 0)) { put(p, within[0]); continue; }
    add(p, [...beside, ...above], p.shape.role === "other");
  }
  return `<g font-family="Atkinson, 'Atkinson Hyperlegible Next', sans-serif" font-weight="700" font-size="${TEXT}" text-anchor="middle" paint-order="stroke" stroke-width="1" stroke-linejoin="round">${out.join("")}</g>`;
}

const ORDER = { goal: 0, other: 1, object: 2 };

/** The drawing without its <svg> element. Without a task: an empty table. */
export function drawing(task: Task | undefined, table: Table, { labels: named = false, robot = true }: Options = {}): string {
  const W = Math.round(table.size[1] * 100), H = Math.round(table.size[0] * 100);
  const placed = task ? place(task, table).sort((a, b) => ORDER[a.shape.role] - ORDER[b.shape.role]) : [];
  const planks = Array.from({ length: Math.ceil(H / 10) - 1 }, (_, i) => `M0 ${(i + 1) * 10}H${W}`).join("");
  const shape = (p: Placed) => p.circle
    ? `<circle cx="${p.circle[0]}" cy="${p.circle[1]}" r="${p.circle[2]}"/>`
    : `<polygon points="${p.points.map((q) => q.join()).join(" ")}"/>`;
  const group = (role: Shape["role"]) => {
    const shapes = placed.filter((p) => p.shape.role === role).map(shape).join("");
    return shapes && `<g fill="${COLOURS[role][0]}" stroke="${COLOURS[role][1]}" stroke-width=".6" stroke-linejoin="round">${shapes}</g>`;
  };
  return (robot ? `<path d="M${W / 2 - 7} ${H + ROBOT}v-4a7 7 0 0 1 14 0v4z" fill="${COLOURS.robot}"/>` : "")
    + `<rect width="${W}" height="${H}" rx="1.2" fill="${COLOURS.wood}"/><path d="${planks}" stroke="${COLOURS.plank}" stroke-width=".25"/>`
    + group("goal") + group("other") + group("object") + (named ? labels(placed, W, H) : "");
}

export function diagram(task: Task | undefined, table: Table, options: Options = {}): string {
  const W = Math.round(table.size[1] * 100), H = Math.round(table.size[0] * 100) + (options.robot === false ? 0 : ROBOT);
  const label = options.title ? `role="img" aria-label="${escape(options.title)}"` : 'aria-hidden="true"';
  return `<svg xmlns="http://www.w3.org/2000/svg" class="diagram" viewBox="0 0 ${W} ${H}" ${label} ${options.attrs ?? ""}>${drawing(task, table, options)}</svg>`;
}

/** What a diagram shows, for people who do not see it. */
export function describe(task: Task): string {
  const names = (role: Shape["role"]) => task.layout.filter((s) => s.role === role).map((s) => s.label).join(", ");
  const parts = [`To move: ${names("object")}`, names("goal") && `Containers and references: ${names("goal")}`, names("other") && `To leave alone: ${names("other")}`];
  return `Table seen from above. ${parts.filter(Boolean).join(". ")}.`;
}

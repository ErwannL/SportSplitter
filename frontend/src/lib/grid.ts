import type { Cell, TimeRow, Workspace } from "../types";
import { fmtClock, toMinutes } from "./teachers";

export type Step = "15" | "30" | "60";
export const STEPS: Step[] = ["15", "30", "60"];

/** Plus petit créneau de la grille, si c'est un pas proposé. */
export function gridStep(rows: TimeRow[]): Step | null {
  const least = String(Math.min(...rows.map((r) => r.minutes)));
  return STEPS.find((s) => s === least) ?? null;
}

interface Piece {
  start: number;
  end: number;
  /** début de la plage sans trou : les pas se comptent depuis là (8h15, 8h45…) */
  anchor: number;
  /** ligne d'origine */
  from: number;
}

/**
 * Change la précision de la grille sans rien perdre : les créneaux sont coupés au pas voulu, puis regroupés seulement
 * si les cases, les disponibilités et les cours sont identiques de part et d'autre.
 */
export function regrid(ws: Workspace, step: Step): Workspace {
  const tt = ws.timetable!;
  const size = Number(step);
  const bounds = tt.rows.map((r) => [toMinutes(r.start), toMinutes(r.end)]);
  // une heure illisible : on ne sait pas découper
  if (bounds.some(([a, b]) => a === null || b === null || a >= b)) return ws;
  const cellAt = new Map<string, Cell>();
  for (const c of tt.cells) for (let k = 0; k < c.rowSpan; k++) cellAt.set(`${c.day}-${c.row + k}`, c);

  const pieces: Piece[] = [];
  let anchor = 0;
  (bounds as [number, number][]).forEach(([a, b], from) => {
    if (pieces.at(-1)?.end !== a) anchor = a;
    let start = a;
    for (let t = anchor + size * (Math.floor((a - anchor) / size) + 1); t < b; t += size) {
      pieces.push({ start, end: t, anchor, from });
      start = t;
    }
    pieces.push({ start, end: b, anchor, from });
  });

  const edges = new Set(ws.teachers.flatMap((x) => x.lessons.flatMap((l) => [l.start, l.end])));
  /** Ce que contient une ligne : si deux lignes voisines ont la même signature, les regrouper ne change rien. */
  const look = (from: number) =>
    JSON.stringify(
      tt.days.map((_, d) => {
        const c = cellAt.get(`${d}-${from}`);
        return c && [c.closed, ...ws.places.map((p) => p.availability[`${c.day}-${c.row}`] ?? [])];
      }),
    );
  const rows: Piece[] = [];
  for (const p of pieces) {
    const prev = rows.at(-1);
    const offset = p.start - p.anchor;
    // seules les coupes au quart d'heure se regroupent : une sonnerie à 9h10 reste une limite
    const optional = offset > 0 && offset % size !== 0 && offset % 15 === 0 && !edges.has(p.start);
    if (prev && optional && look(prev.from) === look(p.from)) prev.end = p.end;
    else rows.push({ ...p });
  }

  const cells: Cell[] = [];
  const origin = new Map<string, string>();
  tt.days.forEach((_, day) =>
    rows.forEach(({ from }, row) => {
      const c = cellAt.get(`${day}-${from}`);
      if (!c) return;
      cells.push({ day, row, rowSpan: 1, closed: c.closed, entries: c.entries });
      origin.set(`${day}-${row}`, `${c.day}-${c.row}`);
    }),
  );
  return {
    ...ws,
    timetable: {
      ...tt,
      cells,
      rows: rows.map(({ start, end }) => ({ label: `${fmtClock(start)} – ${fmtClock(end)}`, start: fmtClock(start), end: fmtClock(end), minutes: end - start })),
    },
    places: ws.places.map((p) => ({
      ...p,
      availability: Object.fromEntries([...origin].flatMap(([id, old]) => (p.availability[old]?.length ? [[id, p.availability[old]]] : []))),
    })),
  };
}

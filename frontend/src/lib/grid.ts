import type { Cell, Place, TimeRow, Timetable, Workspace } from "../types";
import { capacityAt } from "./capacity";
import { fmtClock, toMinutes } from "./teachers";
import { norm } from "./text";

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
        return c && [c.closed, ...ws.places.map((p) => [p.availability[`${c.day}-${c.row}`] ?? [], capacityAt(p, `${c.day}-${c.row}`)])];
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
    places: movePlaces(ws.places, origin),
  };
}

/** Réécrit ce qui dépend des cases (disponibilités, nombre de classes) : nouvelle case -> ancienne case. */
function movePlaces(places: Place[], origin: Map<string, string>): Place[] {
  const move = <T>(from: Record<string, T> = {}) => Object.fromEntries([...origin].flatMap(([id, old]) => (old in from ? [[id, from[old]]] : [])));
  return places.map((p) => ({ ...p, availability: move(p.availability), capacities: move(p.capacities) }));
}

/** Ces deux grilles ont-elles les mêmes heures, et les mêmes jours au début ? Alors rien ne se décale. */
function aligned(a: Timetable, b: Timetable): boolean {
  const hours = (tt: Timetable) => JSON.stringify(tt.rows.map((r) => [r.start, r.end]));
  const days = Math.min(a.days.length, b.days.length);
  const cells = (tt: Timetable) => JSON.stringify(tt.cells.filter((c) => c.day < days).map((c) => `${c.day}-${c.row}`).sort());
  return hours(a) === hours(b) && cells(a) === cells(b) && a.days.slice(0, days).every((d, i) => norm(d) === norm(b.days[i]));
}

/** Change de grille : les disponibilités suivent le jour et l'heure, pas la position de la case. */
export function replaceGrid(ws: Workspace, tt: Timetable | null): Workspace {
  const old = ws.timetable;
  if (!old || !tt || aligned(old, tt)) return { ...ws, timetable: tt };
  const origin = new Map<string, string>();
  for (const c of tt.cells) {
    const start = toMinutes(tt.rows[c.row].start);
    const from = old.cells.find((o) => {
      const [a, b] = [toMinutes(old.rows[o.row].start), toMinutes(old.rows[o.row + o.rowSpan - 1].end)];
      return norm(old.days[o.day]) === norm(tt.days[c.day]) && start !== null && a !== null && b !== null && a <= start && start < b;
    });
    if (from) origin.set(`${c.day}-${c.row}`, `${from.day}-${from.row}`);
  }
  return { ...ws, timetable: tt, places: movePlaces(ws.places, origin) };
}

import type { Place, Segment, Solution, Workspace } from "../types";
import { MODE_PERIODS, PERIODS } from "./periods";
import { EVERYONE, type Filter } from "./filter";

/** Ce que fait une classe pendant une période : une entrée par semaine (A, B), une seule si c'est pareil. */
export interface YearLine {
  sport: string;
  place: Place;
}

export interface YearCourse {
  teacher: string;
  end: number;
  /** nombre de périodes dans l'année */
  count: number;
  /** semaine -> classes */
  classes: string[][];
  /** semaine -> période -> sport et lieu */
  lines: YearLine[][];
}

export interface YearBlock {
  row: number;
  end: number;
  count: number;
  /** `jour-colonne` -> cours */
  cells: Map<string, YearCourse>;
}

/** Toute l'année d'un coup, ou une seule période (`seg`) : un bloc par heure, une colonne par prof et par jour
    (même tableau que l'export Excel). */
export function yearTable(ws: Workspace, sol: Solution, filter: Filter = EVERYONE, seg?: Segment): { lanes: number[]; blocks: YearBlock[] } {
  const classes = new Map(ws.classes.map((c) => [c.id, c.name]));
  const levels = new Map(ws.levels.map((l) => [l.id, l]));
  const sports = new Map(ws.sports.map((s) => [s.id, s.name]));
  const places = new Map(ws.places.map((p) => [p.id, p]));
  const found = new Map<string, YearCourse & { row: number; day: number; id: string }>();
  for (const a of sol.assignments) {
    const level = levels.get(a.levelId);
    if (!level || (seg && !PERIODS[a.period].includes(seg))) continue; // niveau supprimé depuis le calcul, ou autre période
    const periods = seg ? [a.period] : MODE_PERIODS[level.mode];
    for (const p of a.placements) {
      const place = places.get(p.placeId);
      if (!place) continue;
      for (const id of p.teacherIds ?? []) {
        const wanted = { all: true, teacher: id === filter.id, class: (a.classId ?? a.levelId) === filter.id, place: p.placeId === filter.id };
        if (!wanted[filter.kind]) continue;
        const key = `${a.row}-${a.day}-${id}`;
        const teacher = ws.teachers.find((x) => x.id === id)?.name ?? "?";
        const c = found.get(key) ?? { row: a.row, day: a.day, id, teacher, end: 0, count: 0, classes: [], lines: [] };
        found.set(key, c);
        c.end = Math.max(c.end, a.row + a.span);
        c.count = Math.max(c.count, periods.length);
        const name = classes.get(a.classId ?? "") ?? level.name;
        c.classes[a.week] = [...new Set([...(c.classes[a.week] ?? []), name])];
        (c.lines[a.week] ??= [])[periods.indexOf(a.period)] = { sport: sports.get(a.sportId) ?? "?", place };
      }
    }
  }
  const all = [...found.values()];
  const order = new Map(ws.teachers.map((x, i) => [x.id, i]));
  const starts = [...new Set(all.map((c) => c.row))].sort((a, b) => a - b);
  const lanes = ws.timetable!.days.map((_, d) => Math.max(0, ...starts.map((s) => all.filter((c) => c.row === s && c.day === d).length)));
  const usual = new Map<string, number>(); // colonne habituelle d'un prof ce jour-là
  const blocks = starts.map((row) => {
    const cells = new Map<string, YearCourse>();
    const here = all
      .filter((c) => c.row === row)
      .sort((a, b) => Number(usual.has(`${b.day}-${b.id}`)) - Number(usual.has(`${a.day}-${a.id}`)) || order.get(a.id)! - order.get(b.id)!);
    for (const c of here) {
      const free = Array.from({ length: lanes[c.day] }, (_, k) => k).filter((k) => !cells.has(`${c.day}-${k}`));
      const known = usual.get(`${c.day}-${c.id}`);
      const lane = known !== undefined && free.includes(known) ? known : free[0];
      if (known === undefined) usual.set(`${c.day}-${c.id}`, lane);
      cells.set(`${c.day}-${lane}`, c);
    }
    return { row, end: Math.max(...here.map((c) => c.end)), count: Math.max(...here.map((c) => c.count)), cells };
  });
  return { lanes, blocks };
}

/** Semaine A / semaine B : « 4eF/4eD », « /3eC » (semaine B seulement), ou une seule fois si c'est pareil. */
export const byWeek = (values: string[]) => (new Set(values).size === 1 ? values[0] : values.join("/"));

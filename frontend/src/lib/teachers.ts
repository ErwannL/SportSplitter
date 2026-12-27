import type { Lesson, LessonWeek, Level, Teacher, Timetable, Workspace } from "../types";
import { norm } from "./text";

const DAYS = [["lun", "mon"], ["mar", "tue"], ["mer", "wed"], ["jeu", "thu"], ["ven", "fri"], ["sam", "sat"], ["dim", "sun"]];

/** « Lundi », « lun. » et « Monday » désignent le même jour. */
export function dayKey(name: string): string {
  const i = DAYS.findIndex((d) => d.includes(norm(name).slice(0, 3)));
  return i < 0 ? norm(name) : String(i);
}

/** « 8h », « 8h30 », « 08:30 » -> minutes depuis minuit (même lecture que le serveur). */
export function toMinutes(text: string): number | null {
  const m = /^(\d{1,2})\s*(?:[h:]\s*(\d{1,2})?)?(?::\d{2})?$/i.exec(text.trim());
  if (!m) return null;
  const [h, mn] = [Number(m[1]), Number(m[2] ?? 0)];
  return h < 24 && mn < 60 ? h * 60 + mn : null;
}

export const fmtClock = (m: number) => `${Math.floor(m / 60)}h${m % 60 ? String(m % 60).padStart(2, "0") : ""}`;

export interface Rows {
  day: number;
  row: number;
  span: number;
}

/** Lignes de la grille couvertes par un cours, ou null s'il n'y tient pas exactement. */
export function lessonRows(tt: Timetable, l: Lesson): Rows | null {
  const day = tt.days.findIndex((d) => dayKey(d) === dayKey(l.day));
  const row = tt.rows.findIndex((r) => toMinutes(r.start) === l.start);
  const last = tt.rows.findIndex((r) => toMinutes(r.end) === l.end);
  return day < 0 || row < 0 || last < row ? null : { day, row, span: last - row + 1 };
}

/** Cours d'un professeur dans une case. */
export const lessonsAt = (tt: Timetable, t: Teacher, day: number, row: number): Lesson[] =>
  t.lessons.filter((l) => {
    const at = lessonRows(tt, l);
    return at !== null && at.day === day && row >= at.row && row < at.row + at.span;
  });

const sameContent = (a: Lesson, b: Lesson) =>
  a.week === b.week && a.classIds.length === b.classIds.length && a.classIds.every((c) => b.classIds.includes(c));

/**
 * Met des classes dans une case (ou la vide si `classIds` est vide). Les cases voisines des mêmes classes forment un
 * seul cours ; une semaine A et une semaine B peuvent partager la case.
 */
export function paintLesson(tt: Timetable, t: Teacher, day: number, row: number, classIds: string[], week: LessonWeek): Lesson[] {
  const hit = lessonsAt(tt, t, day, row);
  const kept = t.lessons.filter((l) => !hit.includes(l));
  const unit = (l: Omit<Lesson, "start" | "end" | "day">, r: number): Lesson => ({
    ...l,
    day: tt.days[day],
    start: toMinutes(tt.rows[r].start)!,
    end: toMinutes(tt.rows[r].end)!,
  });
  // redécoupe les cours touchés, sans la case peinte (sauf l'autre semaine)
  const pieces: { r: number; l: Lesson }[] = [];
  for (const l of hit) {
    const at = lessonRows(tt, l)!;
    for (let r = at.row; r < at.row + at.span; r++) {
      const other = classIds.length > 0 && week !== "all" && l.week !== "all" && l.week !== week;
      if (r !== row || other) pieces.push({ r, l: unit(l, r) });
    }
  }
  if (classIds.length) pieces.push({ r: row, l: unit({ classIds, week }, row) });
  // les voisins du même jour peuvent se souder à la case peinte
  const rest: Lesson[] = [];
  for (const l of kept) {
    const at = lessonRows(tt, l);
    if (at?.day === day) for (let r = at.row; r < at.row + at.span; r++) pieces.push({ r, l: unit(l, r) });
    else rest.push(l);
  }
  const merged: { last: number; l: Lesson }[] = [];
  for (const p of pieces.sort((a, b) => a.r - b.r)) {
    const prev = merged.find((m) => m.last === p.r - 1 && sameContent(m.l, p.l));
    if (prev) {
      prev.l = { ...prev.l, end: p.l.end };
      prev.last = p.r;
    } else merged.push({ last: p.r, l: p.l });
  }
  return [...rest, ...merged.map((m) => m.l)];
}

/** Minutes d'EPS par semaine (une semaine sur deux compte pour moitié). */
export const weeklyMinutes = (t: Teacher) =>
  t.lessons.reduce((sum, l) => sum + (l.end - l.start) * (l.week === "all" ? 1 : 0.5), 0);

/** Nombre d'activités différentes par période pour un niveau. */
export function activitiesPerPeriod(ws: Workspace, lv: Level): number {
  if (!lv.perSession) return 1;
  if (ws.preferences.scheduling !== "fixed") return Math.max(1, ...lv.cycle.map((w) => w.length));
  const counts = ws.classes
    .filter((c) => c.levelId === lv.id)
    .map((c) => new Set(ws.teachers.flatMap((t) => t.lessons.filter((l) => l.classIds.includes(c.id)).map((l) => `${l.day}-${l.start}-${l.week}`))).size);
  return Math.max(1, ...counts);
}

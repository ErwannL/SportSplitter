import type { Key } from "./i18n";
import { norm } from "./text";
import { lessonRows } from "./teachers";
import type { Params, TargetType, Workspace } from "../types";

export interface Problem {
  key: Key;
  params: Params;
  target?: string;
  targetType: TargetType;
}

export { norm };

export const slotId = (day: number, row: number) => `${day}-${row}`;

export interface StepStatus {
  timetable: boolean;
  levels: boolean;
  sports: boolean;
  places: boolean;
  /** Horaires des profs : tous leurs cours sont utilisables. Sinon : au moins un prof (facultatif, voir `isReady`). */
  teachers: boolean;
  problems: Problem[];
}

/** Emplois du temps des profs : au moins un cours, tous dans la grille, toutes les classes dans un niveau. */
function teacherProblems(ws: Workspace): Problem[] {
  if (!ws.teachers.some((x) => x.lessons.length)) return [{ key: "ready.noTeacher", params: {}, targetType: "teacher" }];
  const out: Problem[] = ws.teachers
    .filter((x) => x.lessons.some((l) => ws.timetable && !lessonRows(ws.timetable, l)))
    .map((x) => ({ key: "ready.offGrid", params: { teacher: x.name }, target: x.id, targetType: "teacher" }));
  const levels = new Set(ws.levels.map((l) => l.id));
  const used = new Set(ws.teachers.flatMap((x) => x.lessons.flatMap((l) => l.classIds)));
  ws.classes
    .filter((c) => used.has(c.id) && !levels.has(c.levelId ?? ""))
    .forEach((c) => out.push({ key: "ready.classNoLevel", params: { level: c.name }, targetType: "level" }));
  return out;
}

export function readiness(ws: Workspace): StepStatus {
  const problems: Problem[] = [];
  const hasTT = !!ws.timetable;
  if (!hasTT) problems.push({ key: "ready.timetable", params: {}, targetType: "timetable" });

  const fixed = ws.preferences.scheduling === "fixed";
  const fromTeachers = fixed ? teacherProblems(ws) : [];
  problems.push(...fromTeachers);
  const teachersOk = fixed ? !fromTeachers.some((p) => p.targetType === "teacher") : ws.teachers.length > 0;
  // avec les emplois du temps des profs, seuls les niveaux qui ont une classe comptent
  const taught = new Set(ws.classes.map((c) => c.levelId));
  const levels = fixed ? ws.levels.filter((l) => taught.has(l.id)) : ws.levels;

  if (!levels.length) problems.push({ key: "ready.noLevel", params: {}, targetType: "level" });
  const sports = new Map(ws.sports.map((s) => [s.id, s]));
  const noSession = levels.filter((l) => !fixed && !l.cycle.some((w) => w.length > 0));
  noSession.forEach((l) =>
    problems.push({ key: "ready.noSession", params: { level: l.name }, target: l.id, targetType: "level" }),
  );
  const noSport = levels.filter((l) => !l.sportIds.some((id) => sports.has(id)));
  noSport.forEach((l) =>
    problems.push({ key: "ready.noSport", params: { level: l.name }, target: l.id, targetType: "level" }),
  );
  const levelsOk = levels.length > 0 && noSession.length === 0 && noSport.length === 0 && !fromTeachers.some((p) => p.targetType === "level");

  const usedSports = new Set(levels.flatMap((l) => l.sportIds).filter((id) => sports.has(id)));
  const places = new Set(ws.places.map((p) => p.id));
  const noPlace = [...usedSports].map((id) => sports.get(id)!).filter((s) => !s.placeIds.some((p) => places.has(p)));
  noPlace.forEach((s) =>
    problems.push({ key: "ready.noPlace", params: { sport: s.name }, target: s.id, targetType: "sport" }),
  );
  const sportsOk = usedSports.size > 0 && noPlace.length === 0;

  const usedPlaces = new Set([...usedSports].flatMap((id) => sports.get(id)!.placeIds));
  const neverAvail = ws.places.filter(
    (p) => usedPlaces.has(p.id) && !Object.values(p.availability).some((a) => a.length > 0),
  );
  neverAvail.forEach((p) =>
    problems.push({ key: "ready.neverAvailable", params: { place: p.name }, target: p.id, targetType: "place" }),
  );
  const placesOk = usedPlaces.size > 0 && neverAvail.length === 0;

  return { timetable: hasTT, levels: levelsOk, sports: sportsOk, places: placesOk, teachers: teachersOk, problems };
}

/** Tout ce qui empêche de générer est dans `problems` ; une grille à remplir par SportSplitter se passe de profs. */
export const isReady = (s: StepStatus) => s.timetable && s.levels && s.sports && s.places && !s.problems.length;

const ROUTES: Record<TargetType, string> = { timetable: "/", level: "/classes", sport: "/sports", place: "/lieux", teacher: "/profs" };

/** Lien vers la section à corriger (avec mise en évidence de l'élément). */
export function targetLink(targetType?: TargetType | null, target?: string | null, ws?: Workspace): string {
  const route = ROUTES[targetType ?? "timetable"];
  const known = ws && target && [...ws.levels, ...ws.sports, ...ws.places, ...ws.teachers].some((x) => x.id === target);
  return known ? `${route}?focus=${encodeURIComponent(target)}` : route;
}

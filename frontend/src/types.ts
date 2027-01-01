export type Segment = "Q1" | "Q2" | "Q3" | "Q4";
export type Mode = "trimestre" | "semestre" | "cycles";
export type Period = "T1" | "T2" | "T3" | "S1" | "S2" | "P1" | "P2" | "P3" | "P4";

export interface TimeRow {
  label: string;
  start: string;
  end: string;
  minutes: number;
}

export interface Entry {
  level: string;
  groups: number;
}

export interface Cell {
  day: number;
  row: number;
  rowSpan: number;
  closed: boolean;
  entries: Entry[];
}

export interface Timetable {
  days: string[];
  rows: TimeRow[];
  cells: Cell[];
  fileName: string;
}

export interface Level {
  id: string;
  name: string;
  mode: Mode;
  sportIds: string[];
  /** rythme : une liste par semaine du cycle (1 à 4), durées des séances en minutes */
  cycle: number[][];
  /** une activité différente à chaque séance de la semaine */
  perSession: boolean;
}

/** jour -> profs choisis ce jour-là (absent = tous) */
export type DayTeachersMap = Record<string, string[]>;

/** Une classe précise (6A). */
export interface SchoolClass {
  id: string;
  name: string;
  levelId: string | null;
}

export type LessonWeek = "all" | "A" | "B";

/** Cours d'un professeur ; heures en minutes depuis minuit. */
export interface Lesson {
  day: string;
  start: number;
  end: number;
  classIds: string[];
  week: LessonWeek;
}

export interface Teacher {
  id: string;
  name: string;
  /** lieux attribués (vide = tous) */
  placeIds: string[];
  /** sports en barrette que ce prof préfère faire seul avec sa classe */
  soloSportIds?: string[];
  lessons: Lesson[];
}

export interface Sport {
  id: string;
  name: string;
  priority: boolean;
  barrette: boolean;
  /** barrette entre niveaux : une 4e peut y aller avec une 3e */
  barretteMixed?: boolean;
  /** faisable dehors même en hiver */
  winterOk?: boolean;
  /** par ordre de préférence */
  placeIds: string[];
  /** sport fait à un cours qui n'a plus de lieu libre pour celui-ci (vide = un autre sport du niveau) */
  backupId?: string | null;
  /** qui encadre ce sport, jour par jour */
  teachersByDay?: DayTeachersMap;
}

export interface Place {
  id: string;
  name: string;
  color: string;
  outdoor: boolean;
  /** classes accueillies en même temps, en général */
  capacity: number;
  /** case de la grille -> autre nombre de classes à cette heure-là */
  capacities?: Record<string, number>;
  /** sport -> nombre de classes quand elles font ce sport ici (absent = comme le lieu) */
  sportCapacity?: Record<string, number>;
  availability: Record<string, Segment[]>;
  /** qui est dans ce lieu, jour par jour */
  teachersByDay?: DayTeachersMap;
}

export interface Settings {
  winterSegments: Segment[];
  winterRule: "soft" | "hard" | "off";
  priorityRequired: boolean;
  barretteMinGroups: number;
  allowRepeat: boolean;
  sameDayAllowed: boolean;
  maxSolutions: number;
  timeLimit: number;
}

export type Params = Record<string, string | number>;
export type TargetType = "level" | "sport" | "place" | "timetable" | "teacher";

export interface Me {
  sub: string;
  email: string;
  name: string;
  role: string;
  permissions: string[];
}

export interface Preferences {
  fillVertical: "top" | "bottom" | "none";
  fillHorizontal: "left" | "right" | "none";
  /** l'établissement a cours le samedi */
  saturday: boolean;
  /** fixed : horaires des emplois du temps des profs ; auto : SportSplitter place les séances */
  scheduling: "auto" | "fixed";
}

export interface Workspace {
  timetable: Timetable | null;
  levels: Level[];
  sports: Sport[];
  places: Place[];
  teachers: Teacher[];
  classes: SchoolClass[];
  settings: Settings;
  preferences: Preferences;
}

export interface Placement {
  placeId: string;
  teacherIds?: string[];
}

export interface Assignment {
  slotId: string;
  levelId: string;
  /** absent si le niveau n'a pas de classes nommées */
  classId?: string | null;
  period: Period;
  sportId: string;
  /** sport de la période, quand ce cours fait exceptionnellement autre chose */
  insteadOf?: string | null;
  placements: Placement[];
  session: number;
  week: number;
  day: number;
  row: number;
  span: number;
  minutes: number;
}

export interface Violation {
  rule: string;
  message: string;
  params?: Params;
  levelId?: string | null;
  period?: Period | null;
  placeId?: string | null;
  /** sport à régler pour changer ça */
  sportId?: string | null;
}

export interface Solution {
  index: number;
  /** niveau (ou classe) -> période -> sports, un par séance si demandé */
  plan: Record<string, Partial<Record<Period, string[]>>>;
  weeks: number;
  fillCost?: number;
  assignments: Assignment[];
  violations: Violation[];
}

export interface Issue {
  severity: "error" | "warning";
  code: string;
  message: string;
  target?: string | null;
  targetType?: TargetType | null;
  params?: Params;
}

export interface SolveResult {
  status: "ok" | "relaxed" | "infeasible";
  solutions: Solution[];
  totalFound: number;
  truncated: boolean;
  issues: Issue[];
}

export interface ImportReport {
  teachers: { id: string; name: string; lessons: number; classes: string[] }[];
  ignored: { teacher: string; day: string; time: string; text: string }[];
  problems: { file: string; message: string }[];
}

export interface ImportResult extends ImportReport {
  workspace: Workspace;
}

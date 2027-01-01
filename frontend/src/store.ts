import { create } from "zustand";
import { api } from "./lib/api";
import { placeColor, vividColors } from "./lib/colors";
import { regrid, replaceGrid, type Step } from "./lib/grid";
import { norm } from "./lib/readiness";
import type { DayTeachersMap, ImportReport, ImportResult, Issue, Level, Place, Preferences, SchoolClass, Settings, SolveResult, Sport, Teacher, Timetable, Workspace } from "./types";

export const LEVEL_PRESETS: Record<string, string[]> = {
  Primaire: ["CP", "CE1", "CE2", "CM1", "CM2"],
  Collège: ["6e", "5e", "4e", "3e"],
  Lycée: ["2nde", "1re", "Terminale"],
  Université: ["L1", "L2", "L3", "M1", "M2"],
};

/**
 * Règles habituelles du collège : en 6e, une activité différente par séance et par trimestre (6 dans l'année) ;
 * en 5e, 4e et 3e, la même activité aux deux séances et 4 activités dans l'année.
 */
const LEVEL_DEFAULTS: Record<string, Partial<Level>> = {
  "6e": { perSession: true, cycle: [[120, 120]] },
  "5e": { mode: "cycles", cycle: [[120, 60]] },
  "4e": { mode: "cycles", cycle: [[120, 60]] },
  "3e": { mode: "cycles", cycle: [[120, 60]] },
};

const newLevel = (name: string): Level => ({
  id: newId("lvl"),
  name,
  mode: "trimestre",
  sportIds: [],
  cycle: [[120]],
  perSession: false,
  ...structuredClone(LEVEL_DEFAULTS[name] ?? {}),
});

/** Ancienne clé (avant les comptes), migrée vers la clé de l'utilisateur à sa première connexion. */
export const LEGACY_LOCAL_KEY = "sportsplitter.workspace";
export const localKey = (sub: string) => `${LEGACY_LOCAL_KEY}.${sub}`;

interface LocalCopy {
  ws: Partial<Workspace>;
  /** true : modifications pas encore enregistrées sur le serveur (session expirée, hors ligne…) */
  dirty: boolean;
}

export function readLocal(sub: string): LocalCopy | null {
  const key = localKey(sub);
  let raw = localStorage.getItem(key);
  const legacy = localStorage.getItem(LEGACY_LOCAL_KEY);
  if (raw === null && legacy !== null) {
    raw = JSON.stringify({ ws: JSON.parse(legacy), dirty: false });
    localStorage.setItem(key, raw);
  }
  if (legacy !== null) localStorage.removeItem(LEGACY_LOCAL_KEY);
  return raw === null ? null : (JSON.parse(raw) as LocalCopy);
}

function writeLocal(sub: string, ws: Workspace, dirty: boolean) {
  if (sub) localStorage.setItem(localKey(sub), JSON.stringify({ ws, dirty }));
}

/** Au-delà, les variantes n'apportent plus rien (même limite que le serveur). */
export const MAX_SOLUTIONS = 30;

export const defaultSettings = (): Settings => ({
  winterSegments: ["Q2", "Q3"],
  winterRule: "soft",
  priorityRequired: true,
  barretteMinGroups: 2,
  allowRepeat: false,
  sameDayAllowed: false,
  maxSolutions: MAX_SOLUTIONS,
  timeLimit: 20,
});

export const defaultPreferences = (): Preferences => ({ fillVertical: "top", fillHorizontal: "left", saturday: false, scheduling: "auto" });

export const SATURDAY = "Samedi";

/** Ajoute ou retire la colonne du samedi (cases ouvertes) dans la grille. */
export function withSaturday(tt: Timetable, on: boolean): Timetable {
  const idx = tt.days.findIndex((d) => norm(d) === norm(SATURDAY));
  if (on && idx < 0) {
    const day = tt.days.length;
    return {
      ...tt,
      days: [...tt.days, SATURDAY],
      cells: [...tt.cells, ...tt.rows.map((_, row) => ({ day, row, rowSpan: 1, closed: false, entries: [] }))],
    };
  }
  if (!on && idx >= 0) {
    return {
      ...tt,
      days: tt.days.filter((_, i) => i !== idx),
      cells: tt.cells.filter((c) => c.day !== idx).map((c) => (c.day > idx ? { ...c, day: c.day - 1 } : c)),
    };
  }
  return tt;
}

export const emptyWorkspace = (): Workspace => ({
  timetable: null,
  levels: [],
  sports: [],
  places: [],
  teachers: [],
  classes: [],
  settings: defaultSettings(),
  preferences: defaultPreferences(),
});

/** Anciennes versions : le niveau portait un nombre de classes en même temps. Il devient des classes nommées. */
type OldLevel = Level & { groups?: number };

function namedClasses(ws: Partial<Workspace>): SchoolClass[] {
  const out = [...(ws.classes ?? [])];
  if (ws.preferences?.scheduling === "fixed") return out;
  for (const { id, name, groups = 1 } of (ws.levels ?? []) as OldLevel[]) {
    if (groups < 2 || out.some((c) => c.levelId === id)) continue;
    for (let i = 0; i < groups; i++) out.push({ id: `${id}-${i}`, name: nextClassName(name, out.map((c) => c.name)), levelId: id });
  }
  return out;
}

/** Complète un espace de travail chargé (anciennes versions sans certains champs). */
export const hydrate = (ws: Partial<Workspace>): Workspace => ({
  ...emptyWorkspace(),
  ...ws,
  levels: ((ws.levels ?? []) as OldLevel[]).map(({ groups: _, ...l }) => ({ ...l, cycle: l.cycle ?? [[120]], perSession: l.perSession ?? false })),
  classes: namedClasses(ws).map((c) => ({ ...c, name: className(c.name) })),
  settings: { ...defaultSettings(), ...ws.settings },
  preferences: { ...defaultPreferences(), ...ws.preferences },
});

let counter = 0;
export const newId = (prefix: string) => `${prefix}_${Date.now().toString(36)}${(counter++).toString(36)}`;

/** Nom de classe libre : 6A, 6B… ou « Terminale A ». */
export function nextClassName(level: string, taken: string[]): string {
  const used = new Set(taken.map((x) => norm(className(x))));
  const digit = /^([1-6])\s*(e|nde|re)$/.exec(level)?.[1];
  const prefix = digit ?? (/\d$/.test(level) ? level : `${level} `);
  const name = (i: number) => prefix + (i < 26 ? String.fromCharCode(65 + i) : i + 1);
  let i = 0;
  while (used.has(norm(name(i)))) i++;
  return name(i);
}

/** « 6eE », « 6 e e » et « 6 E » : la même classe, écrite « 6E ». « 6e » en minuscule reste le niveau. */
export const className = (text: string) =>
  text
    .trim()
    .replace(/^(?:([3-6])\s*e|(1)\s*re|(2)\s*nde)\s*([a-z]\d?)$/i, (_, a?: string, b?: string, c?: string, letter = "") => `${a ?? b ?? c}${letter.toUpperCase()}`)
    .replace(/^([1-6])\s*([A-Za-df-z])$/, (_, level: string, letter: string) => level + letter.toUpperCase());

/** Niveau d'une classe d'après son nom : « 6A » va en « 6e », « CM1 B » en « CM1 ». */
export const levelOf = (levels: Level[], name: string): Level | undefined => {
  const digit = /^([1-6])[A-Z]\d?$/.exec(name)?.[1];
  const byLength = [...levels].sort((a, b) => a.name.length - b.name.length);
  return digit
    ? byLength.find((l) => new RegExp(`^${digit}\\s*(e|è|nd|re)`, "i").test(l.name))
    : byLength.reverse().find((l) => norm(name).startsWith(norm(l.name)));
};

/** Premier nom libre : « Sport 3 », « Sport 4 »… */
export function freeName(make: (n: number) => string, taken: string[]): string {
  const used = new Set(taken.map(norm));
  let n = taken.length + 1;
  while (used.has(norm(make(n)))) n++;
  return make(n);
}

/** Nombre de classes d'un niveau ; sans classes nommées, il compte pour une. */
export const classCount = (ws: Workspace, lv: Level) => ws.classes.filter((c) => c.levelId === lv.id).length || 1;

type SaveState = "idle" | "saving" | "saved" | "offline";

/** Nombre de retours en arrière possibles. */
const MAX_UNDO = 50;

interface State {
  ws: Workspace;
  /** États précédents, du plus ancien au plus récent (non sauvegardés). */
  past: Workspace[];
  /** Dernière suppression, proposée à l'annulation. */
  removed: string | null;
  undo: () => void;
  forgetRemoved: () => void;
  loaded: boolean;
  save: SaveState;
  result: SolveResult | null;
  /** Problèmes du dernier calcul impossible ; gardés (marqués « périmés ») après modification. */
  lastIssues: { issues: Issue[]; stale: boolean } | null;
  /** Bilan du dernier import d'emplois du temps de profs (affiché jusqu'à sa fermeture). */
  importReport: ImportReport | null;
  /** utilisateur connecté (clé de la sauvegarde locale) */
  sub: string;
  load: (sub: string) => Promise<void>;
  /** Déconnexion : vide l'état en mémoire (la copie locale de l'utilisateur est gardée). */
  clear: () => void;
  setTimetable: (t: Timetable | null) => void;
  /** Change la précision de la grille (quart d'heure, demi-heure, heure). */
  setStep: (step: Step) => void;
  applyImport: (r: ImportResult) => void;
  closeReport: () => void;
  addTeacher: (name: string) => string;
  updateTeacher: (id: string, patch: Partial<Teacher>) => void;
  /** ce prof veut-il ou non la barrette pour ce sport ? (bascule) */
  toggleSolo: (teacherId: string, sportId: string) => void;
  removeTeacher: (id: string) => void;
  /** Crée la classe (ou retrouve celle du même nom) et la met dans ce niveau. */
  addClass: (name: string, levelId: string | null) => string;
  /** Ajoute des classes au niveau, ou retire les dernières (jamais une classe qui a des cours). */
  setClassCount: (levelId: string, count: number) => void;
  updateClass: (id: string, patch: Partial<SchoolClass>) => void;
  /** Supprime la classe et ses cours. */
  removeClass: (id: string) => void;
  addLevel: (name?: string) => string;
  addLevels: (names: string[]) => void;
  updateLevel: (id: string, patch: Partial<Level>) => void;
  /** Donne aux autres niveaux les sports de celui-ci (en plus des leurs). */
  shareSports: (id: string) => void;
  removeLevel: (id: string) => void;
  addSport: (name: string) => string;
  updateSport: (id: string, patch: Partial<Sport>) => void;
  removeSport: (id: string) => void;
  addPlace: (name: string) => string;
  updatePlace: (id: string, patch: Partial<Place>) => void;
  /** toutes les couleurs des lieux deviennent franches */
  vividPlaces: () => void;
  removePlace: (id: string) => void;
  updateSettings: (patch: Partial<Settings>) => void;
  updatePreferences: (patch: Partial<Preferences>) => void;
  setResult: (r: SolveResult | null) => void;
  /** Sauvegarde immédiatement les modifications en attente (fermeture de l'onglet…). */
  flush: () => Promise<void>;
  reset: () => void;
}

let timer: ReturnType<typeof setTimeout> | undefined;
let pending = false;

export const useStore = create<State>((set, get) => {
  /** Modifie l'espace de travail, invalide le résultat et sauvegarde (différé). */
  const change = (ws: Workspace, past: Workspace[], removed: string | null) => {
    const last = get().lastIssues;
    set({ ws, past, removed, result: null, save: "saving", lastIssues: last && { ...last, stale: true } });
    clearTimeout(timer);
    pending = true;
    timer = setTimeout(flush, 500);
  };
  /** Un geste continu (peindre des cases, régler une valeur) ne compte que pour un retour en arrière. */
  const mutate = (fn: (ws: Workspace) => Workspace, removed: string | null = null) => {
    const { ws, past } = get();
    change(fn(ws), pending && !removed ? past : [...past, ws].slice(-MAX_UNDO), removed);
  };
  const nameOf = (list: { id: string; name: string }[], id: string) => list.find((x) => x.id === id)?.name ?? null;

  const flush = async () => {
    clearTimeout(timer);
    if (!pending) return;
    pending = false;
    const { ws, sub } = get();
    writeLocal(sub, ws, true); // gardée localement tant que le serveur ne l'a pas confirmée
    try {
      await api.saveWorkspace(ws);
      writeLocal(sub, ws, false);
      set({ save: "saved" });
    } catch {
      set({ save: "offline" });
    }
  };

  return {
    ws: emptyWorkspace(),
    past: [],
    removed: null,
    loaded: false,
    save: "idle",
    result: null,
    lastIssues: null,
    importReport: null,

    sub: "",

    undo() {
      const { past } = get();
      if (past.length) change(past[past.length - 1], past.slice(0, -1), null);
    },
    forgetRemoved: () => set({ removed: null }),

    async load(sub) {
      set({ sub, past: [], removed: null });
      const local = readLocal(sub);
      try {
        const server = await api.loadWorkspace();
        if (local?.dirty) {
          // modifications faites avant l'expiration de la session : on les reprend et on les renvoie
          set({ ws: hydrate({ ...local.ws, settings: server.settings }), loaded: true, save: "saving" });
          pending = true;
          await flush();
        } else {
          set({ ws: hydrate(server), loaded: true, save: "saved" });
        }
      } catch {
        set({ ws: hydrate(local?.ws ?? {}), loaded: true, save: "offline" });
      }
    },

    clear: () => {
      clearTimeout(timer);
      pending = false;
      set({ ws: emptyWorkspace(), past: [], removed: null, loaded: false, sub: "", result: null, lastIssues: null, importReport: null, save: "idle" });
    },

    setStep: (step) => mutate((ws) => regrid(ws, step)),
    setTimetable: (t) => mutate((ws) => replaceGrid(ws, t)),

    applyImport({ workspace, ...report }) {
      if (report.teachers.length) {
        // le serveur ne touche ni aux sports ni aux règles
        const { timetable, places, levels, teachers, classes, preferences } = workspace;
        mutate((ws) => hydrate({ ...ws, timetable, places, levels, teachers, classes, preferences }));
      }
      set({ importReport: report });
    },
    closeReport: () => set({ importReport: null }),

    addTeacher(name) {
      const id = newId("prf");
      mutate((ws) => ({ ...ws, teachers: [...ws.teachers, { id, name, placeIds: [], lessons: [] }] }));
      return id;
    },
    updateTeacher: (id, patch) =>
      mutate((ws) => ({ ...ws, teachers: ws.teachers.map((x) => (x.id === id ? { ...x, ...patch } : x)) })),
    toggleSolo: (teacherId, sportId) =>
      mutate((ws) => ({
        ...ws,
        teachers: ws.teachers.map((x) => {
          const solo = x.soloSportIds ?? [];
          return x.id === teacherId ? { ...x, soloSportIds: solo.includes(sportId) ? solo.filter((s) => s !== sportId) : [...solo, sportId] } : x;
        }),
      })),
    removeTeacher: (id) => mutate((ws) => {
      const without = <T extends { teachersByDay?: DayTeachersMap }>(x: T): T =>
        x.teachersByDay
          ? { ...x, teachersByDay: Object.fromEntries(Object.entries(x.teachersByDay).map(([d, ids]) => [d, ids.filter((t) => t !== id)])) }
          : x;
      return { ...ws, teachers: ws.teachers.filter((x) => x.id !== id), sports: ws.sports.map(without), places: ws.places.map(without) };
    }, nameOf(get().ws.teachers, id)),

    addClass(text, levelId) {
      const name = className(text);
      const existing = get().ws.classes.find((c) => norm(c.name) === norm(name));
      if (existing) {
        get().updateClass(existing.id, { levelId });
        return existing.id;
      }
      const id = newId("cls");
      mutate((ws) => ({ ...ws, classes: [...ws.classes, { id, name, levelId }] }));
      return id;
    },
    setClassCount: (levelId, count) =>
      mutate((ws) => {
        const busy = new Set(ws.teachers.flatMap((x) => x.lessons.flatMap((l) => l.classIds)));
        const level = ws.levels.find((l) => l.id === levelId)!;
        let classes = ws.classes;
        const members = () => classes.filter((c) => c.levelId === levelId);
        while (members().length < count)
          classes = [...classes, { id: newId("cls"), name: nextClassName(level.name, classes.map((c) => c.name)), levelId }];
        const extra = members().length - count;
        const spare = extra > 0 ? members().filter((c) => !busy.has(c.id)).slice(-extra) : [];
        classes = classes.filter((c) => !spare.includes(c));
        return { ...ws, classes };
      }),
    updateClass: (id, patch) =>
      mutate((ws) => ({ ...ws, classes: ws.classes.map((c) => (c.id === id ? { ...c, ...patch } : c)) })),
    removeClass: (id) =>
      mutate((ws) => ({
        ...ws,
        classes: ws.classes.filter((c) => c.id !== id),
        teachers: ws.teachers.map((x) => ({
          ...x,
          lessons: x.lessons
            .map((l) => ({ ...l, classIds: l.classIds.filter((c) => c !== id) }))
            .filter((l) => l.classIds.length > 0),
        })),
      }), nameOf(get().ws.classes, id)),

    addLevel(name) {
      const level = newLevel(name ?? `Niveau ${get().ws.levels.length + 1}`);
      mutate((ws) => ({ ...ws, levels: [...ws.levels, level] }));
      return level.id;
    },

    addLevels(names) {
      mutate((ws) => {
        const known = new Set(ws.levels.map((l) => norm(l.name)));
        const extra = names
          .filter((n) => !known.has(norm(n)))
          .map(newLevel);
        return { ...ws, levels: [...ws.levels, ...extra] };
      });
    },

    updateLevel: (id, patch) =>
      mutate((ws) => ({ ...ws, levels: ws.levels.map((l) => (l.id === id ? { ...l, ...patch } : l)) })),

    shareSports: (id) =>
      mutate((ws) => {
        const mine = ws.levels.find((l) => l.id === id)!.sportIds;
        return { ...ws, levels: ws.levels.map((l) => ({ ...l, sportIds: [...new Set([...l.sportIds, ...mine])] })) };
      }),

    removeLevel: (id) => mutate((ws) => {
        const busy = new Set(ws.teachers.flatMap((x) => x.lessons.flatMap((l) => l.classIds)));
        return {
          ...ws,
          levels: ws.levels.filter((l) => l.id !== id),
          // une classe qui a des cours reste, sans niveau
          classes: ws.classes.filter((c) => c.levelId !== id || busy.has(c.id)).map((c) => (c.levelId === id ? { ...c, levelId: null } : c)),
        };
      }, nameOf(get().ws.levels, id)),

    addSport(name) {
      const existing = get().ws.sports.find((s) => norm(s.name) === norm(name));
      if (existing) return existing.id;
      const id = newId("spt");
      mutate((ws) => ({ ...ws, sports: [...ws.sports, { id, name, priority: false, barrette: false, placeIds: [] }] }));
      return id;
    },

    updateSport: (id, patch) =>
      mutate((ws) => ({ ...ws, sports: ws.sports.map((s) => (s.id === id ? { ...s, ...patch } : s)) })),

    removeSport: (id) =>
      mutate((ws) => ({
        ...ws,
        sports: ws.sports.filter((s) => s.id !== id).map((s) => (s.backupId === id ? { ...s, backupId: null } : s)),
        levels: ws.levels.map((l) => ({ ...l, sportIds: l.sportIds.filter((s) => s !== id) })),
        teachers: ws.teachers.map((x) => ({ ...x, soloSportIds: (x.soloSportIds ?? []).filter((s) => s !== id) })),
        places: ws.places.map((p) => ({ ...p, sportCapacity: Object.fromEntries(Object.entries(p.sportCapacity ?? {}).filter(([s]) => s !== id)) })),
      }), nameOf(get().ws.sports, id)),

    addPlace(name) {
      const existing = get().ws.places.find((p) => norm(p.name) === norm(name));
      if (existing) return existing.id;
      const id = newId("plc");
      mutate((ws) => ({
        ...ws,
        places: [
          ...ws.places,
          {
            id,
            name,
            color: placeColor(name, id, ws.places.map((p) => p.color)),
            outdoor: false,
            capacity: 1,
            availability: {},
          },
        ],
      }));
      return id;
    },

    vividPlaces: () =>
      mutate((ws) => ({ ...ws, places: vividColors(ws.places) })),

    updatePlace: (id, patch) =>
      mutate((ws) => ({ ...ws, places: ws.places.map((p) => (p.id === id ? { ...p, ...patch } : p)) })),

    removePlace: (id) =>
      mutate((ws) => ({
        ...ws,
        places: ws.places.filter((p) => p.id !== id),
        sports: ws.sports.map((s) => ({ ...s, placeIds: s.placeIds.filter((p) => p !== id) })),
        teachers: ws.teachers.map((x) => ({ ...x, placeIds: x.placeIds.filter((p) => p !== id) })),
      }), nameOf(get().ws.places, id)),

    updatePreferences: (patch) =>
      mutate((ws) => ({
        ...(ws.timetable && patch.saturday !== undefined ? replaceGrid(ws, withSaturday(ws.timetable, patch.saturday)) : ws),
        preferences: { ...ws.preferences, ...patch },
      })),

    updateSettings: (patch) => mutate((ws) => ({ ...ws, settings: { ...ws.settings, ...patch } })),

    setResult: (result) =>
      set({
        result,
        lastIssues: result?.status === "infeasible" ? { issues: result.issues, stale: false } : result ? null : get().lastIssues,
      }),

    flush,

    reset: () => mutate(() => emptyWorkspace()),
  };
});

import { describe, expect, it, vi } from "vitest";
import { fixedWs, jsonRes, mockFetch, readyWs } from "./test/utils";
import type { Level } from "./types";
import { emptyWorkspace, hydrate, LEGACY_LOCAL_KEY, localKey, newId, readLocal, useStore } from "./store";

const st = () => useStore.getState();

describe("store", () => {
  it("load depuis l'API", async () => {
    mockFetch(async () => jsonRes({ levels: [] }));
    await st().load("u1");
    expect(st().loaded).toBe(true);
    expect(st().save).toBe("saved");
    expect(st().ws.settings.maxSolutions).toBe(30);
  });
  it("load hors ligne : localStorage ou vide", async () => {
    await st().load("u1");
    expect(st().save).toBe("offline");
    expect(st().ws).toEqual(emptyWorkspace());
    localStorage.setItem("sportsplitter.workspace.u1", JSON.stringify({ ws: readyWs(), dirty: false }));
    await st().load("u1");
    expect(st().ws.levels).toHaveLength(2);
  });
  it("sauvegarde différée et flush", async () => {
    vi.useFakeTimers();
    const f = mockFetch(async () => jsonRes({}));
    useStore.setState({ sub: "u1" });
    st().addLevel();
    expect(st().save).toBe("saving");
    expect(st().ws.levels[0]).toMatchObject({ name: "Niveau 1", cycle: [[120]] });
    await vi.advanceTimersByTimeAsync(600);
    expect(f).toHaveBeenCalledTimes(1);
    expect(st().save).toBe("saved");
    expect(JSON.parse(localStorage.getItem("sportsplitter.workspace.u1")!)).toMatchObject({ dirty: false, ws: { levels: [{ name: "Niveau 1" }] } });
    await st().flush();
    expect(f).toHaveBeenCalledTimes(1);
    mockFetch(async () => jsonRes({}, 500));
    st().addLevel("X");
    await st().flush();
    expect(st().save).toBe("offline");
    expect(JSON.parse(localStorage.getItem("sportsplitter.workspace.u1")!).dirty).toBe(true);
  });
  it("sans utilisateur : rien n'est écrit localement", async () => {
    mockFetch(async () => jsonRes({}));
    st().addLevel();
    await st().flush();
    expect(localStorage.length).toBe(0);
  });
  it("migration de l'ancienne clé", () => {
    localStorage.setItem(LEGACY_LOCAL_KEY, JSON.stringify(readyWs()));
    expect(readLocal("u1")).toEqual({ ws: readyWs(), dirty: false });
    expect(localStorage.getItem(LEGACY_LOCAL_KEY)).toBeNull();
    expect(JSON.parse(localStorage.getItem(localKey("u1"))!).ws.levels).toHaveLength(2);
    // copie utilisateur existante : pas écrasée, ancienne clé supprimée quand même
    localStorage.setItem(localKey("u2"), JSON.stringify({ ws: { levels: [] }, dirty: true }));
    localStorage.setItem(LEGACY_LOCAL_KEY, JSON.stringify(readyWs()));
    expect(readLocal("u2")).toEqual({ ws: { levels: [] }, dirty: true });
    expect(localStorage.getItem(LEGACY_LOCAL_KEY)).toBeNull();
    expect(readLocal("u3")).toBeNull();
  });
  it("load : copie locale non synchronisée reprise et renvoyée", async () => {
    const local = { ...readyWs(), settings: { ...readyWs().settings, timeLimit: 3 } };
    localStorage.setItem(localKey("u1"), JSON.stringify({ ws: local, dirty: true }));
    const f = mockFetch(async (_u, init) => jsonRes(init?.method === "PUT" ? {} : { levels: [], settings: { timeLimit: 9 } }));
    await st().load("u1");
    expect(st().ws.levels).toHaveLength(2);
    expect(st().ws.settings.timeLimit).toBe(9);
    const put = f.mock.calls.find(([, i]) => i?.method === "PUT")!;
    expect(JSON.parse(put[1]!.body as string).levels).toHaveLength(2);
    expect(JSON.parse(localStorage.getItem(localKey("u1"))!).dirty).toBe(false);
    expect(st().save).toBe("saved");
  });
  it("clear", () => {
    useStore.setState({ ws: readyWs(), sub: "u1", loaded: true });
    st().addLevel("Z");
    st().clear();
    expect(st()).toMatchObject({ ws: emptyWorkspace(), sub: "", loaded: false, save: "idle" });
  });
  it("mutations", () => {
    useStore.setState({ ws: readyWs() });
    st().addLevels(["6E", "4e"]);
    expect(st().ws.levels.map((l) => l.name)).toEqual(["6e", "5e", "4e"]);
    expect(st().ws.levels[2]).toMatchObject({ mode: "cycles", cycle: [[120, 60]], perSession: false });
    st().updateLevel("l6", { name: "Sixième" });
    st().updateLevel("nope", { name: "?" });
    st().removeLevel("l5");
    expect(st().addSport(" foot ")).toBe("s1");
    const s2 = st().addSport("Tennis");
    st().updateSport(s2, { priority: true });
    st().updateSport("s1", { barrette: true });
    expect(st().addPlace("stade")).toBe("p1");
    const p2 = st().addPlace("Gym");
    st().updatePlace(p2, { capacity: 3 });
    st().updatePlace("p1", { capacity: 4 });
    st().removePlace("p1");
    expect(st().ws.sports[0].placeIds).toEqual([]);
    st().removeSport("s1");
    expect(st().ws.levels[0].sportIds).toEqual([]);
    st().updateSettings({ timeLimit: 5 });
    expect(st().ws.settings.timeLimit).toBe(5);
    st().setTimetable(null);
    st().setResult({ status: "ok", solutions: [], totalFound: 0, truncated: false, issues: [] });
    expect(st().result).not.toBeNull();
    st().reset();
    expect(st().ws).toEqual(emptyWorkspace());
  });
  it("helpers", () => {
    expect(newId("a")).not.toBe(newId("a"));
    expect(hydrate({}).settings.winterRule).toBe("soft");
    expect(hydrate({}).settings).toMatchObject({ sameDayAllowed: false, maxSolutions: 30 });
    expect(hydrate({}).levels).toEqual([]);
    const old = { id: "a", name: "6e", mode: "trimestre", sportIds: [] } as unknown as Level;
    expect(hydrate({ levels: [old, readyWs().levels[1]] }).levels).toEqual([
      { ...old, cycle: [[120]], perSession: false },
      readyWs().levels[1],
    ]);
  });
  it("l'ancien « classes en même temps » devient des classes nommées", () => {
    const levels = [
      { ...readyWs().levels[0], groups: 2 },
      { ...readyWs().levels[1], groups: 3 },
    ];
    const classes = [{ id: "x", name: "5eA", levelId: "l5" }];
    const ws = hydrate({ levels, classes });
    expect(ws.classes.map((c) => c.name)).toEqual(["5eA", "6eA", "6eB"]);
    expect(ws.levels[0]).not.toHaveProperty("groups");
    expect(hydrate({ levels, classes, preferences: { ...readyWs().preferences, scheduling: "fixed" } }).classes).toEqual(classes);
  });
  it("changer de grille garde les disponibilités au bon jour et à la bonne heure", () => {
    const base = fixedWs(); // lundi, mardi ; 8h, 9h, 10h
    base.places[0] = { ...base.places[0], availability: { "0-1": ["Q1"], "1-2": ["Q2"] }, capacities: { "0-1": 3 } };
    useStore.setState({ ws: base });
    const old = base.timetable!;
    const row = (start: string, end: string) => ({ label: "", start, end, minutes: 60 });
    const grid = (days: string[], rows: ReturnType<typeof row>[]) => ({
      ...old, days, rows, cells: days.flatMap((_, day) => rows.map((__, r) => ({ day, row: r, rowSpan: 1, closed: false, entries: [] }))),
    });
    // le mardi passe en premier, une heure s'ajoute le matin, une autre est illisible
    st().setTimetable(grid(["MARDI", "Lundi", "Jeudi"], [row("7h", "8h"), row("9h", "10h"), row("10h30", "11h"), row("?", "")]));
    expect(st().ws.places[0]).toMatchObject({ availability: { "0-2": ["Q2"], "1-1": ["Q1"] }, capacities: { "1-1": 3 } });
    expect(Object.keys(st().ws.places[0].availability)).toHaveLength(2);
    // une ancienne grille illisible ne dit rien
    st().setTimetable(grid(["Lundi"], [row("8h", "9h")]));
    expect(st().ws.places[0].availability).toEqual({});
    // le samedi au bout : rien ne bouge
    useStore.setState({ ws: base });
    st().updatePreferences({ saturday: true });
    expect(st().ws.places[0].availability).toEqual(base.places[0].availability);
    // le samedi au milieu : les jours suivants suivent
    useStore.setState({ ws: { ...base, timetable: { ...old, days: ["Samedi", "Mardi"] } } });
    st().updatePreferences({ saturday: false });
    expect(st().ws.places[0].availability).toEqual({ "0-2": ["Q2"] });
  });
});

describe("profs et classes", () => {
  const load = () => useStore.setState({ ws: fixedWs() });
  it("ajoute, modifie et supprime un prof", () => {
    load();
    const id = st().addTeacher("Eve");
    st().updateTeacher(id, { placeIds: ["p1"] });
    expect(st().ws.teachers[2]).toEqual({ id, name: "Eve", placeIds: ["p1"], lessons: [] });
    st().removePlace("p1");
    expect(st().ws.teachers.every((x) => x.placeIds.length === 0)).toBe(true);
    st().removeTeacher(id);
    expect(st().ws.teachers).toHaveLength(2);
  });
  it("une classe supprimée quitte les cours, un cours sans classe disparaît", () => {
    load();
    st().removeClass("a");
    expect(st().ws.teachers.map((x) => x.lessons.map((l) => l.classIds))).toEqual([[["c"]], [["b"]]]);
  });
  it("retrouve une classe par son nom et la change de niveau", () => {
    load();
    expect(st().addClass(" 6EA ", "l5")).toBe("a");
    expect(st().ws.classes[0].levelId).toBe("l5");
    st().addClass("4eA", null);
    expect(st().ws.classes).toHaveLength(4);
    st().removeLevel("l5");
    expect(st().ws.classes.map((c) => c.levelId)).toEqual([null, "l6", null, null]);
  });
  it("les niveaux du collège ont leurs règles", () => {
    useStore.setState({ ws: emptyWorkspace() });
    st().addLevels(["6e", "5e"]);
    expect(st().ws.levels).toMatchObject([{ mode: "trimestre", perSession: true }, { mode: "cycles", perSession: false }]);
  });
  it("applique un import sans toucher aux sports, et garde l'espace si rien n'a été lu", () => {
    const report = { teachers: [{ id: "t1", name: "Ada", lessons: 2, classes: ["6eA"] }], ignored: [], problems: [] };
    useStore.setState({ ws: { ...emptyWorkspace(), sports: readyWs().sports } });
    st().applyImport({ workspace: { ...fixedWs(), sports: [] }, ...report });
    expect(st().ws.teachers).toHaveLength(2);
    expect(st().ws.sports).toHaveLength(1);
    expect(st().importReport).toEqual(report);
    st().applyImport({ workspace: emptyWorkspace(), ...report, teachers: [] });
    expect(st().ws.teachers).toHaveLength(2);
    st().closeReport();
    expect(st().importReport).toBeNull();
  });
});

import { describe, expect, it } from "vitest";
import { fixedWs } from "../test/utils";
import type { Lesson } from "../types";
import { activitiesPerPeriod, dayKey, fmtClock, lessonRows, lessonsAt, paintLesson, toMinutes, weeklyMinutes } from "./teachers";

const tt = fixedWs().timetable!;
const teacher = (lessons: Lesson[] = []) => ({ id: "t", name: "T", placeIds: [], lessons });
const le = (over: Partial<Lesson> = {}): Lesson => ({ day: "Lundi", start: 480, end: 540, classIds: ["a"], week: "all", ...over });

describe("heures et jours", () => {
  it("lit les heures comme le serveur", () => {
    expect(["8h", "8h30", "08:30", "8", "8:30:00", "midi", "25h", "8h75"].map(toMinutes)).toEqual([480, 510, 510, 480, 510, null, null, null]);
    expect([fmtClock(480), fmtClock(545)]).toEqual(["8h", "9h05"]);
  });
  it("reconnaît le même jour écrit autrement", () => {
    expect(dayKey("Lun.")).toBe(dayKey("Monday"));
    expect(dayKey("J1")).toBe("j1");
  });
  it("place un cours dans la grille ou rend null", () => {
    expect(lessonRows(tt, le({ end: 600 }))).toEqual({ day: 0, row: 0, span: 2 });
    expect(lessonRows(tt, le({ day: "Samedi" }))).toBeNull();
    expect(lessonRows(tt, le({ start: 490 }))).toBeNull();
    expect(lessonRows(tt, le({ end: 1000 }))).toBeNull();
  });
});

describe("paintLesson", () => {
  it("soude les cases voisines, puis coupe un cours en deux", () => {
    let t = teacher();
    for (const row of [0, 2, 1]) t = teacher(paintLesson(tt, t, 0, row, ["a"], "all"));
    expect(t.lessons).toEqual([le({ end: 660 })]);
    t = teacher(paintLesson(tt, t, 0, 1, [], "all"));
    expect(t.lessons).toEqual([le(), le({ start: 600, end: 660 })]);
  });
  it("remplace la classe et garde les autres jours et les cours hors grille", () => {
    const other = le({ day: "Mardi" });
    const off = le({ day: "Samedi" });
    expect(paintLesson(tt, teacher([le(), other, off]), 0, 0, ["b"], "all")).toEqual([other, off, le({ classIds: ["b"] })]);
  });
  it("semaine A et semaine B partagent une case ; « toutes » les remplace", () => {
    const both = paintLesson(tt, teacher([le({ week: "A" })]), 0, 0, ["b"], "B");
    expect(both.map((l) => l.week)).toEqual(["A", "B"]);
    expect(paintLesson(tt, teacher(both), 0, 0, ["c"], "all")).toEqual([le({ classIds: ["c"] })]);
    expect(lessonsAt(tt, teacher(both), 0, 0)).toHaveLength(2);
  });
});

describe("totaux", () => {
  it("minutes par semaine", () => {
    expect(weeklyMinutes(teacher([le(), le({ week: "A" })]))).toBe(90);
  });
  it("activités par période", () => {
    const ws = fixedWs();
    const lv = { ...ws.levels[0], cycle: [[60, 60]] };
    expect(activitiesPerPeriod(ws, lv)).toBe(1);
    expect(activitiesPerPeriod(ws, { ...lv, perSession: true })).toBe(2); // 6eA a deux cours
    ws.preferences.scheduling = "auto";
    expect(activitiesPerPeriod(ws, { ...lv, perSession: true })).toBe(2);
  });
});

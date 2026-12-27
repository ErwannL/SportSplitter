import { describe, expect, it } from "vitest";
import { fixedWs } from "../test/utils";
import type { Workspace } from "../types";
import { gridStep, regrid } from "./grid";

const starts = (ws: Workspace) => ws.timetable!.rows.map((r) => r.start);
const withRows = (rows: [string, string, number][], patch: Partial<Workspace> = {}): Workspace => ({
  ...fixedWs(),
  teachers: [],
  timetable: {
    days: ["Lundi"], fileName: "",
    rows: rows.map(([start, end, minutes]) => ({ label: start, start, end, minutes })),
    cells: rows.map((_, row) => ({ day: 0, row, rowSpan: 1, closed: false, entries: [] })),
  },
  ...patch,
});

describe("précision de la grille", () => {
  it("coupe au quart d'heure, garde fermetures et disponibilités, et revient à l'identique", () => {
    const ws = { ...fixedWs(), teachers: [] };
    const fine = regrid(ws, "15");
    expect(fine.timetable!.rows).toHaveLength(12);
    expect(fine.timetable!.rows[1]).toEqual({ label: "8h15 – 8h30", start: "8h15", end: "8h30", minutes: 15 });
    expect(gridStep(fine.timetable!.rows)).toBe("15");
    expect(fine.timetable!.cells.filter((c) => c.closed).map((c) => [c.day, c.row])).toEqual([[0, 8], [0, 9], [0, 10], [0, 11]]);
    expect(Object.keys(fine.places[0].availability)).toEqual(["0-0", "0-1", "0-2", "0-3"]);
    const back = regrid(fine, "60");
    expect(starts(back)).toEqual(["8h", "9h", "10h"]);
    expect(back.places[0].availability).toEqual(ws.places[0].availability);
  });
  it("ne regroupe pas des quarts d'heure différents ni la limite d'un cours", () => {
    const fine = regrid({ ...fixedWs(), teachers: [] }, "15");
    fine.timetable!.cells = fine.timetable!.cells.map((c) => (c.day === 1 && c.row === 1 ? { ...c, closed: true } : c));
    expect(starts(regrid(fine, "30")).slice(0, 3)).toEqual(["8h", "8h15", "8h30"]);
    const busy = regrid(fixedWs(), "15");
    busy.teachers[0].lessons = [{ day: "Mardi", start: 495, end: 555, classIds: ["a"], week: "all" }];
    expect(starts(regrid(busy, "60"))).toEqual(["8h", "8h15", "9h", "9h15", "10h"]);
  });
  it("compte depuis le début de chaque plage et garde les sonneries irrégulières", () => {
    const ws = withRows([["8h15", "9h10", 55], ["9h10", "9h45", 35], ["10h05", "11h05", 60]]);
    expect(starts(regrid(ws, "30"))).toEqual(["8h15", "8h45", "9h10", "9h15", "10h05", "10h35"]);
    expect(starts(regrid(ws, "60"))).toEqual(["8h15", "9h10", "9h15", "10h05"]);
  });
  it("cellules fusionnées ou absentes, heures illisibles", () => {
    const ws = withRows([["8h", "8h30", 30], ["8h30", "9h", 30], ["9h", "9h30", 30]], {});
    ws.timetable!.cells = [{ day: 0, row: 0, rowSpan: 2, closed: true, entries: [] }];
    ws.places[0].availability = { "0-0": ["Q1"] };
    const fine = regrid(ws, "15");
    expect(fine.timetable!.cells.map((c) => c.row)).toEqual([0, 1, 2, 3]);
    expect(Object.keys(fine.places[0].availability)).toHaveLength(4);
    expect(starts(regrid(fine, "60"))).toEqual(["8h", "9h"]);
    const odd = withRows([["M1", "", 0]]);
    expect(regrid(odd, "15")).toBe(odd);
    expect(gridStep(odd.timetable!.rows)).toBeNull();
  });
});

import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { vi } from "vitest";
import { useStore } from "../store";
import type { Me, Workspace } from "../types";
import { defaultPreferences, defaultSettings } from "../store";

export function Loc() {
  const l = useLocation();
  return <div data-testid="loc">{l.pathname + l.search}</div>;
}

export function renderAt(ui: ReactElement, path = "/", route = "*") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path={route} element={<>{ui}<Loc /></>} />
      </Routes>
    </MemoryRouter>,
  );
}

export const jsonRes = (body: unknown, status = 200) =>
  ({ ok: status < 400, status, json: () => Promise.resolve(body), blob: () => Promise.resolve(new Blob(["x"])) }) as Response;

export function mockFetch(impl: (url: string, init?: RequestInit) => Promise<Response>) {
  const f = vi.fn(impl);
  vi.stubGlobal("fetch", f);
  return f;
}

export const readyWs = (): Workspace => ({
  timetable: {
    days: ["Lundi", "Mardi"],
    rows: [
      { label: "M1", start: "8h", end: "10h", minutes: 120 },
      { label: "M2", start: "", end: "", minutes: 60 },
    ],
    cells: [
      { day: 0, row: 0, rowSpan: 1, closed: false, entries: [{ level: "6e", groups: 2 }] },
      { day: 1, row: 0, rowSpan: 1, closed: false, entries: [{ level: "5e", groups: 1 }] },
      { day: 0, row: 1, rowSpan: 1, closed: true, entries: [] },
    ],
    fileName: "edt.xlsx",
  },
  levels: [
    { id: "l6", name: "6e", mode: "trimestre", sportIds: ["s1"], groups: 2, cycle: [[120]], perSession: false },
    { id: "l5", name: "5e", mode: "semestre", sportIds: ["s1"], groups: 1, cycle: [[60], [120]], perSession: false },
  ],
  sports: [{ id: "s1", name: "Foot", priority: true, barrette: false, placeIds: ["p1"] }],
  places: [
    { id: "p1", name: "Stade", color: "#10b981", outdoor: true, capacity: 2, availability: { "0-0": ["Q1", "Q2", "Q3", "Q4"] } },
  ],
  teachers: [],
  classes: [],
  settings: defaultSettings(),
  preferences: defaultPreferences(),
});

export const setWs = (ws: Workspace) => useStore.setState({ ws });

export const ADMIN_ME: Me = {
  sub: "u1",
  email: "admin@example.org",
  name: "Admin",
  role: "admin",
  permissions: ["edit_workspace", "edit_rules"],
};

export const profMe = (): Me => ({ sub: "u2", email: "prof@example.org", name: "Prof", role: "prof", permissions: [] });

/** Emplois du temps de deux profs : Ada a 6eA le lundi (semaine A : aussi 5eB le mardi), Bob a 6eA + 6eB le mardi. */
export const fixedWs = (): Workspace => {
  const ws = readyWs();
  return {
    ...ws,
    timetable: {
      days: ["Lundi", "Mardi"],
      rows: [8, 9, 10].map((h) => ({ label: `${h}h`, start: `${h}h`, end: `${h + 1}h`, minutes: 60 })),
      cells: [0, 1].flatMap((day) => [0, 1, 2].map((row) => ({ day, row, rowSpan: 1, closed: day === 0 && row === 2, entries: [] }))),
      fileName: "",
    },
    classes: [
      { id: "a", name: "6eA", levelId: "l6" },
      { id: "b", name: "6eB", levelId: "l6" },
      { id: "c", name: "5eB", levelId: "l5" },
    ],
    teachers: [
      {
        id: "t1", name: "Ada", placeIds: ["p1"],
        lessons: [
          { day: "Lundi", start: 480, end: 600, classIds: ["a"], week: "all" },
          { day: "Mardi", start: 480, end: 540, classIds: ["c"], week: "A" },
        ],
      },
      { id: "t2", name: "Bob", placeIds: [], lessons: [{ day: "Mardi", start: 600, end: 660, classIds: ["a", "b"], week: "all" }] },
    ],
    preferences: { ...ws.preferences, scheduling: "fixed" },
  };
};

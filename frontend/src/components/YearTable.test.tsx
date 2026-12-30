import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EVERYONE } from "../lib/filter";
import { byWeek, yearTable } from "../lib/year";
import { fixedWs, setWs } from "../test/utils";
import type { Period, Solution } from "../types";
import { YearTable } from "./YearTable";

const at = (classId: string | null, teacherIds: string[] | undefined, over: Partial<Solution["assignments"][0]> = {}, placeId = "p1"): Solution["assignments"][0] => ({
  slotId: "x", session: 0, classId, levelId: "l6", period: "T1" as Period, sportId: "s1", week: 0, day: 0, row: 0, span: 1, minutes: 60,
  placements: [{ placeId, teacherIds }], ...over,
});
const sol = (assignments: Solution["assignments"], weeks = 1): Solution => ({ index: 0, weeks, violations: [], plan: {}, assignments });

describe("toute l'année sur un tableau", () => {
  it("une colonne par prof, qui garde sa place d'une heure à l'autre", () => {
    const { lanes, blocks } = yearTable(fixedWs(), sol([
      at("a", ["t1"]), at("b", ["t2"], { row: 1 }), at("a", ["t2"], { row: 2 }), at("b", ["t1"], { row: 2 }),
    ]));
    expect(lanes).toEqual([2, 0]);
    expect(blocks.map((b) => [...b.cells].map(([k, c]) => [k, c.teacher]))).toEqual([
      [["0-0", "Ada"]], [["0-0", "Bob"]], [["0-0", "Ada"], ["0-1", "Bob"]],
    ]);
  });
  it("ignore ce qui a été supprimé depuis, et filtre", () => {
    const ws = fixedWs();
    const s = sol([
      at("a", ["t1"]), at("gone", ["gone"], { day: 1, sportId: "gone" }), at("a", ["t1"], { levelId: "gone" }), at("a", ["t1"], {}, "gone"), at("a", undefined),
      at(null, ["t2"], { row: 1 }),
    ]);
    const cells = (f = EVERYONE) => yearTable(ws, s, f).blocks.flatMap((b) => [...b.cells.values()].map((c) => `${c.teacher} ${c.classes[0]} ${c.lines[0][0].sport}`));
    expect(cells()).toEqual(["Ada 6eA Foot", "? 6e ?", "Bob 6e Foot"]);
    expect(cells({ kind: "teacher", id: "t2" })).toEqual(["Bob 6e Foot"]);
    expect(cells({ kind: "class", id: "l6" })).toEqual(["Bob 6e Foot"]);
    expect(cells({ kind: "place", id: "nope" })).toEqual([]);
  });
  it("semaines A et B : deux moitiés quand elles diffèrent", () => {
    const ws = fixedWs();
    setWs(ws);
    render(<YearTable filter={EVERYONE} sol={sol([
      at("a", ["t1"]), at("b", ["t1"]), at("b", ["t1"], { week: 1, sportId: "gone" }),
      at("a", ["t2"]), at("a", ["t2"], { week: 1 }),
      at("b", ["t2"], { day: 1, week: 1 }),
    ], 2)} />);
    const table = within(screen.getByRole("table"));
    expect(table.getByText("6eA + 6eB/6eB")).toBeInTheDocument();
    expect(table.getByText("/6eB")).toBeInTheDocument();
    expect(table.getByText("6eA")).toBeInTheDocument();
    expect(table.getByTitle("6eA + 6eB · Foot · Stade")).toHaveTextContent("A Foot");
    expect(table.getByTitle("6eB · ? · Stade")).toHaveTextContent("B ?");
    expect(table.getByTitle("6eA · Foot · Stade")).toHaveTextContent(/^\s*Foot$/);
    expect(byWeek(["x", "x"])).toBe("x");
  });
});

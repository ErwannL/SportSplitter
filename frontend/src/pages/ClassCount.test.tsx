import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { nextClassName, useStore } from "../store";
import { fixedWs, readyWs, renderAt, setWs } from "../test/utils";
import { ClassesPage } from "./Classes";
import { PlacesPage } from "./Places";
import { PlanningPage } from "./Planning";

const ws = () => useStore.getState().ws;
const names = () => ws().classes.filter((c) => c.levelId === "l6").map((c) => c.name);

describe("nombre de classes par niveau", () => {
  it("ajoute, renomme et retire des classes", async () => {
    setWs(readyWs());
    renderAt(<ClassesPage />, "/classes");
    const u = userEvent.setup();
    const col = within(document.getElementById("col-l6")!);
    const total = within(col.getAllByTitle("Toutes les classes du niveau dans l'établissement").at(-1)!);
    expect(col.getByText(/^2 classe\(s\), 2 à la fois : 1 horaire/)).toBeInTheDocument();
    await u.click(total.getByLabelText("Plus"));
    expect(names()).toEqual(["6eA", "6eB", "6eC"]);
    expect(col.getByText(/^3 classe\(s\), 2 à la fois : 2 horaire/)).toBeInTheDocument();
    const field = col.getByLabelText("Nom de la classe 6eC");
    fireEvent.change(field, { target: { value: " 603 " } });
    fireEvent.blur(field);
    expect(names()).toEqual(["6eA", "6eB", "603"]);
    const again = col.getByLabelText("Nom de la classe 603") as HTMLInputElement;
    fireEvent.change(again, { target: { value: " " } });
    fireEvent.blur(again);
    expect(again.value).toBe("603");
    await u.click(total.getByLabelText("Moins"));
    await u.click(total.getByLabelText("Moins"));
    expect(names()).toEqual(["6eA"]);
    expect(ws().levels[0].groups).toBe(1); // jamais plus de classes ensemble que de classes
  });
  it("ne retire jamais une classe qui a des cours", () => {
    setWs(fixedWs());
    useStore.getState().setClassCount("l6", 1);
    expect(names()).toEqual(["6eA", "6eB"]);
    useStore.getState().setClassCount("l6", 3);
    useStore.getState().setClassCount("l6", 1);
    expect(names()).toEqual(["6eA", "6eB"]);
  });
  it("choisit un nom libre", () => {
    expect(nextClassName("6e", ["6EA"])).toBe("6eB");
    expect(nextClassName("Terminale", [])).toBe("Terminale A");
    expect(nextClassName("L1", Array.from({ length: 26 }, (_, i) => `L1${String.fromCharCode(65 + i)}`))).toBe("L127");
  });
});

describe("quarts d'heure", () => {
  it("la grille passe au quart d'heure depuis Planning, et reste lisible dans Lieux", async () => {
    const w = fixedWs();
    w.preferences.scheduling = "auto";
    w.timetable = {
      ...w.timetable!,
      rows: [{ label: "", start: "8h", end: "15h", minutes: 420 }],
      cells: [0, 1].map((day) => ({ day, row: 0, rowSpan: 1, closed: false, entries: [] })),
    };
    setWs(w);
    const { unmount } = renderAt(<PlanningPage />);
    await userEvent.click(screen.getByText("15 min"));
    expect(ws().timetable!.rows).toHaveLength(28);
    expect(screen.getByText("8h15")).toBeInTheDocument();
    unmount();
    renderAt(<PlacesPage />, "/lieux");
    expect(screen.getAllByText("Année")).toHaveLength(28);
  });
});

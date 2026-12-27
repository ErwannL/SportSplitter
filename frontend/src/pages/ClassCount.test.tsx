import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { nextClassName, useStore } from "../store";
import { fixedWs, readyWs, renderAt, setWs } from "../test/utils";
import { ClassesPage } from "./Classes";
import { PlacesPage } from "./Places";
import { SportsPage } from "./Sports";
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
    // le nombre de classes en même temps se règle dans Lieux, pas ici
    expect(col.queryByText("Classes en même temps")).toBeNull();
    expect(col.getByText(/allez dans Lieux/)).toBeInTheDocument();
    await u.click(total.getByLabelText("Plus"));
    await u.click(total.getByLabelText("Plus"));
    expect(names()).toEqual(["6eA", "6eB", "6eC"]);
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

describe("classes en même temps : selon le lieu, l'heure et le sport", () => {
  const p1 = () => ws().places[0];
  const box = (id: string) => screen.getByTestId(`avail-p1-${id}`);
  it("peint un nombre de classes sur les heures", async () => {
    setWs(readyWs()); // stade : 2 classes, libre le lundi
    renderAt(<PlacesPage />, "/lieux");
    const u = userEvent.setup();
    expect(box("0-0")).toHaveTextContent(/^Année$/);
    await u.click(screen.getByText("Combien de classes ?"));
    expect(box("0-0")).toHaveTextContent(/^2$/);
    expect(box("1-0")).toBeEmptyDOMElement();
    // 1 classe le lundi ; 1 aussi le mardi, qui s'ouvre
    fireEvent.pointerDown(box("0-0").parentElement!);
    fireEvent.pointerEnter(box("1-0").parentElement!);
    fireEvent.pointerUp(window);
    expect(p1().capacities).toEqual({ "0-0": 1, "1-0": 1 });
    expect(p1().availability["1-0"]).toHaveLength(4);
    // revenir au nombre habituel enlève l'exception
    await u.click(screen.getByRole("radio", { name: "2" }));
    fireEvent.pointerDown(box("1-0").parentElement!);
    expect(p1().capacities).toEqual({ "0-0": 1 });
    await u.click(screen.getByRole("button", { name: "Quand est-il libre ?" }));
    expect(box("0-0")).toHaveTextContent("Année×1");
    expect(box("1-0")).toHaveTextContent("Année×2");
  });
  it("limite un sport dans un lieu, et l'affiche dans Sports", async () => {
    setWs(readyWs());
    const { unmount } = renderAt(<PlacesPage />, "/lieux");
    const u = userEvent.setup();
    const foot = () => within(screen.getByTitle("Classes à la fois quand elles font : Foot"));
    expect(foot().getByLabelText("Plus")).toBeDisabled();
    await u.click(foot().getByLabelText("Moins"));
    expect(p1().sportCapacity).toEqual({ s1: 1 });
    unmount();
    const sports = renderAt(<SportsPage />, "/sports");
    expect(screen.getByText("1 classe(s) à la fois")).toBeInTheDocument();
    sports.unmount();
    renderAt(<PlacesPage />, "/lieux");
    await u.click(foot().getByLabelText("Plus"));
    expect(p1().sportCapacity).toEqual({});
    // un lieu à une classe n'a rien à préciser par sport
    useStore.getState().updatePlace("p1", { capacity: 1, sportCapacity: { s1: 1 } });
    await screen.findByText("En général");
    expect(screen.queryByText("Pour : Foot")).toBeNull();
    useStore.getState().removeSport("s1");
    expect(p1().sportCapacity).toEqual({});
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

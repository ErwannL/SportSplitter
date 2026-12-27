import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { PlacesPage } from "../pages/Places";
import { SportsPage } from "../pages/Sports";
import { useStore } from "../store";
import { fixedWs, readyWs, renderAt, setWs } from "../test/utils";

const ws = () => useStore.getState().ws;

describe("prof par jour", () => {
  it("sur un sport : Ada le lundi, Bob le mardi, puis retrait", async () => {
    setWs({ ...fixedWs(), sports: [{ ...fixedWs().sports[0], teachersByDay: { lundi: ["parti"] } }] });
    renderAt(<SportsPage />, "/sports");
    const u = userEvent.setup();
    await u.selectOptions(screen.getByLabelText("Ajouter un prof le Lundi"), "Ada");
    await u.selectOptions(screen.getByLabelText("Ajouter un prof le Mardi"), "Bob");
    expect(ws().sports[0].teachersByDay).toEqual({ Lundi: ["t1"], Mardi: ["t2"] });
    await u.selectOptions(screen.getByLabelText("Ajouter un prof le Lundi"), "Bob");
    expect(ws().sports[0].teachersByDay!.Lundi).toEqual(["t1", "t2"]);
    expect(screen.queryByLabelText("Ajouter un prof le Lundi")).toBeNull(); // plus personne à ajouter
    await u.click(screen.getByLabelText("Retirer Bob le Mardi"));
    expect(ws().sports[0].teachersByDay).toEqual({ Lundi: ["t1", "t2"] });
    useStore.getState().removeTeacher("t1");
    expect(ws().sports[0].teachersByDay).toEqual({ Lundi: ["t2"] });
  });
  it("sur un lieu", async () => {
    setWs(fixedWs());
    renderAt(<PlacesPage />, "/lieux");
    await userEvent.selectOptions(screen.getByLabelText("Ajouter un prof le Mardi"), "Bob");
    expect(ws().places[0].teachersByDay).toEqual({ Mardi: ["t2"] });
  });
  it("sans prof ni grille : lien vers Profs", () => {
    setWs({ ...readyWs(), timetable: null });
    renderAt(<SportsPage />, "/sports");
    expect(screen.getByText("Ajoutez d'abord vos profs")).toHaveAttribute("href", "/profs");
  });
});

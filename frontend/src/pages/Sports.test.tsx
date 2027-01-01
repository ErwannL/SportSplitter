import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { useStore } from "../store";
import { readyWs, renderAt, setWs } from "../test/utils";
import { SportsPage } from "./Sports";

const ws = () => useStore.getState().ws;

describe("SportsPage", () => {
  it("vide : aller aux classes", async () => {
    renderAt(<SportsPage />, "/sports");
    await userEvent.click(screen.getByText("Aller aux classes"));
    expect(screen.getByTestId("loc")).toHaveTextContent("/classes");
  });
  it("cases, lieux, ajout", async () => {
    const w = readyWs();
    w.sports.push({ id: "s2", name: "Hand", priority: false, barrette: false, placeIds: ["ghost"] });
    w.places.push({ id: "p2", name: "Gym", color: "#6366f1", outdoor: false, capacity: 1, availability: {} });
    setWs(w);
    renderAt(<SportsPage />, "/sports");
    const u = userEvent.setup();
    const foot = within(document.getElementById("col-s1")!);
    const hand = within(document.getElementById("col-s2")!);
    expect(hand.getByText("Aucune classe")).toBeInTheDocument();
    expect(foot.getByText("DEHORS")).toBeInTheDocument();
    expect(hand.queryByText("Dehors, même en hiver")).toBeNull(); // aucun lieu dehors
    await u.click(foot.getByText("Dehors, même en hiver"));
    expect(ws().sports[0].winterOk).toBe(true);
    await u.click(foot.getByText("Prioritaire"));
    await u.click(foot.getByText("Barrette"));
    expect(ws().sports[0]).toMatchObject({ priority: false, barrette: true });
    await u.click(foot.getByLabelText("Retirer Stade"));
    expect(ws().sports[0].placeIds).toEqual([]);
    await u.click(hand.getByText("Ajouter"));
    await u.click(hand.getByText("Gym"));
    expect(ws().sports[1].placeIds).toEqual(["ghost", "p2"]);
    expect(hand.queryByText(/Le 1 d'abord/)).toBeNull(); // un seul lieu : pas d'ordre à dire
    await u.keyboard("Piscine{Enter}");
    expect(ws().places.map((p) => p.name)).toContain("Piscine");
    expect(ws().sports[1].placeIds).toHaveLength(3);
    // l'ordre des lieux est une préférence : 1, 2, 3, et une flèche pour monter
    await u.keyboard("Dojo{Enter}");
    const names = () => ws().sports[1].placeIds.map((id) => ws().places.find((p) => p.id === id)!.name);
    expect(hand.getByText(/Le 1 d'abord/)).toBeInTheDocument();
    expect(hand.queryByLabelText("Faire monter Gym")).toBeNull();
    await u.click(hand.getByLabelText("Faire monter Dojo"));
    expect(names()).toEqual(["Gym", "Dojo", "Piscine"]);
    await u.click(screen.getByText("Ajouter un sport"));
    expect(ws().sports[2].name).toBe("Sport 3");
    const input = foot.getByDisplayValue("Foot");
    await u.clear(input);
    await u.type(input, "Futsal{Enter}");
    expect(ws().sports[0].name).toBe("Futsal");
    await u.click(hand.getByLabelText("Supprimer"));
    expect(ws().sports).toHaveLength(2);
  });
  it("barrette : dit ce que ça impose, et si aucun lieu n'est assez grand", async () => {
    const w = readyWs();
    w.sports[0].barrette = true;
    w.places[0].capacity = 1;
    setWs(w);
    renderAt(<SportsPage />, "/sports");
    expect(screen.getByText(/n'est placé que si 2 classes/)).toBeInTheDocument();
    expect(screen.getByText(/ne pourront pas le faire/)).toBeInTheDocument();
    act(() => useStore.getState().updatePlace("p1", { capacity: 2 }));
    expect(screen.queryByText(/ne pourront pas le faire/)).toBeNull();
    const who = within(screen.getByRole("group", { name: "Avec qui ?" }));
    expect(who.getByText("Même niveau")).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(who.getByText("Tous niveaux"));
    expect(ws().sports[0].barretteMixed).toBe(true);
    await userEvent.click(screen.getByText("Barrette"));
    expect(screen.queryByText(/n'est placé que si/)).toBeNull();
    act(() => useStore.setState({ ws: { ...ws(), preferences: { ...ws().preferences, scheduling: "fixed" } } }));
    await userEvent.click(screen.getByText("Barrette"));
    expect(screen.getByText(/seule à ses heures y va seule/)).toBeInTheDocument();
  });
  it("sport de remplacement : choisi, retiré, oublié avec le sport supprimé", async () => {
    const w = readyWs();
    w.preferences.scheduling = "fixed";
    w.sports = [{ ...w.sports[0], name: "Bad" }, { ...w.sports[0], id: "tt", name: "Ping" }, { ...w.sports[0], id: "co", name: "Orientation", barrette: true }];
    setWs(w);
    renderAt(<SportsPage />, "/sports");
    const pick = screen.getAllByLabelText(/S'il n'y a plus de place/)[0];
    expect(within(pick).getAllByRole("option").map((o) => o.textContent)).toEqual(["Un autre sport de son niveau", "Ping"]); // ni lui-même, ni une barrette
    await userEvent.selectOptions(pick, "Ping");
    expect(ws().sports[0].backupId).toBe("tt");
    await userEvent.selectOptions(pick, "");
    expect(ws().sports[0].backupId).toBeNull();
    await userEvent.selectOptions(pick, "Ping");
    act(() => useStore.getState().removeSport("tt"));
    expect(ws().sports[0].backupId).toBeNull();
  });
});

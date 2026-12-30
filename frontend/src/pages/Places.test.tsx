import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { useStore } from "../store";
import { fixedWs, readyWs, renderAt, setWs } from "../test/utils";
import { PlacesPage } from "./Places";

const ws = () => useStore.getState().ws;
const place = (id: string) => ws().places.find((p) => p.id === id)!;
const cell = (pid: string, sid: string) => screen.getByTestId(`avail-${pid}-${sid}`).parentElement!;

describe("PlacesPage", () => {
  it("sans emploi du temps", async () => {
    renderAt(<PlacesPage />, "/lieux");
    await userEvent.click(screen.getByText("Importer"));
    expect(screen.getByTestId("loc")).toHaveTextContent(/^\/$/);
  });
  it("sans lieu : ajout du premier", async () => {
    setWs({ ...readyWs(), places: [] });
    renderAt(<PlacesPage />, "/lieux");
    await userEvent.click(screen.getByText("Ajouter un lieu"));
    expect(ws().places[0].name).toBe("Gymnase");
  });
  it("pinceau, couleurs, capacité, remplissage", async () => {
    const w = readyWs();
    w.places.push({ id: "p2", name: "Gym", color: "#10b982", outdoor: false, capacity: 1, availability: {} });
    setWs(w);
    renderAt(<PlacesPage />, "/lieux");
    const u = userEvent.setup();
    expect(screen.getByText(/Couleur proche de « Gym »/)).toBeInTheDocument();

    // pinceau "Toute l'année" sur une case pleine : retire, et le glisser propage le retrait
    fireEvent.pointerDown(cell("p1", "0-0"));
    fireEvent.pointerEnter(cell("p1", "1-0"));
    fireEvent.pointerEnter(cell("p2", "1-0"));
    expect(place("p1").availability).toEqual({ "0-0": [], "1-0": [] });
    expect(place("p2").availability).toEqual({});
    fireEvent.pointerUp(window);
    fireEvent.pointerEnter(cell("p1", "0-0"));
    expect(place("p1").availability["0-0"]).toEqual([]);

    await u.click(screen.getByRole("radio", { name: "S1" }));
    fireEvent.pointerDown(cell("p2", "0-0"));
    expect(place("p2").availability["0-0"]).toEqual(["Q1", "Q2"]);
    await u.click(screen.getByRole("radio", { name: /Effacer/ }));
    fireEvent.pointerDown(cell("p2", "0-0"));
    expect(place("p2").availability["0-0"]).toEqual([]);
    fireEvent.pointerUp(window);

    const gym = within(document.getElementById("col-p2")!);
    // une couleur proche d'une autre reste permise : simple alerte, qui propose de changer l'autre
    fireEvent.change(gym.getByLabelText("Couleur personnalisée"), { target: { value: "#00c814" } });
    fireEvent.change(within(document.getElementById("col-p1")!).getByLabelText("Couleur personnalisée"), { target: { value: "#00c815" } });
    expect(gym.getByLabelText("#00c814")).toHaveAttribute("title", "Proche de la couleur de « Stade »");
    await u.click(gym.getByText("Changer la couleur de « Stade »"));
    expect(place("p2").color).toBe("#00c814");
    expect(screen.queryByText(/Couleur proche de/)).toBeNull();
    await u.click(gym.getByLabelText("#0033ff"));
    expect(place("p2").color).toBe("#0033ff");
    fireEvent.change(gym.getByLabelText("Couleur personnalisée"), { target: { value: "#123456" } });
    expect(place("p2").color).toBe("#123456");
    await u.click(gym.getByLabelText("Couleur automatique"));
    expect(place("p2").color).not.toBe("#123456");
    // d'un clic, toutes les couleurs ternes deviennent franches
    fireEvent.change(gym.getByLabelText("Couleur personnalisée"), { target: { value: "#cc4455" } });
    await u.click(screen.getByText("Couleurs vives pour tous les lieux"));
    expect(place("p2").color).toBe("#e6001f");
    expect(screen.queryByText("Couleurs vives pour tous les lieux")).toBeNull();

    expect(gym.getByLabelText("Moins")).toBeDisabled();
    expect(place("p2").capacity).toBe(1);
    await u.click(gym.getByLabelText("Plus"));
    expect(place("p2").capacity).toBe(2);
    await u.click(gym.getByText("Dehors"));
    expect(place("p2").outdoor).toBe(true);
    expect(gym.getByText(/évité en hiver/)).toBeInTheDocument();
    await u.click(gym.getByText("Tout"));
    expect(place("p2").availability).toEqual({ "0-0": ["Q1", "Q2", "Q3", "Q4"], "1-0": ["Q1", "Q2", "Q3", "Q4"] });
    await u.click(gym.getByText("Vider"));
    expect(place("p2").availability).toEqual({ "0-0": [], "1-0": [] });

    const name = gym.getByDisplayValue("Gym");
    await u.clear(name);
    await u.type(name, "Salle{Enter}");
    expect(place("p2").name).toBe("Salle");
    await u.click(screen.getByText("Ajouter un lieu"));
    expect(ws().places[2].name).toBe("Lieu 3");
    await u.click(gym.getByLabelText("Supprimer"));
    expect(ws().places).toHaveLength(2);
  });
});

describe("PlacesPage : profs attribués", () => {
  it("attribue, crée et retire un prof depuis le lieu", async () => {
    setWs(fixedWs());
    renderAt(<PlacesPage />, "/lieux");
    const u = userEvent.setup();
    const places = () => ws().teachers.map((x) => x.placeIds);
    expect(screen.getByText("Ada", { ignore: "option" })).toBeInTheDocument();
    await u.click(screen.getByText("Ajouter"));
    await u.click(screen.getByText("Bob", { ignore: "option" }));
    expect(places()).toEqual([["p1"], ["p1"]]);
    await u.type(screen.getByPlaceholderText("Nom du prof…"), "Eve{Enter}");
    expect(ws().teachers[2]).toMatchObject({ name: "Eve", placeIds: ["p1"] });
    await u.click(screen.getByLabelText("Retirer Ada"));
    expect(places()).toEqual([[], ["p1"], ["p1"]]);
  });
  it("le pinceau couvre aussi les 4 périodes", async () => {
    setWs(readyWs());
    renderAt(<PlacesPage />, "/lieux");
    await userEvent.click(screen.getByText("Vider"));
    await userEvent.click(screen.getByRole("radio", { name: "P2" }));
    fireEvent.pointerDown(document.querySelector('[data-testid^="avail-p1-0-0"]')!.parentElement!);
    expect(ws().places[0].availability["0-0"]).toEqual(["Q2"]);
  });
  it("dit quand le lieu est libre et pour combien de classes", async () => {
    const w = readyWs();
    w.places[0] = { ...w.places[0], capacity: 9, availability: { "0-0": ["Q2", "Q3"] } };
    setWs(w);
    renderAt(<PlacesPage />, "/lieux");
    const u = userEvent.setup();
    const box = (id: string) => screen.getByTestId(`avail-p1-${id}`);
    expect(box("0-0")).toHaveTextContent(/^T2$/);
    expect(box("0-0").title).toBe("Déc – Janv, Févr – Mars · 9 classe(s) à la fois");
    expect(box("1-0").title).toBe("Jamais disponible");
    fireEvent.pointerDown(cell("p1", "0-0"));
    expect(box("0-0")).toHaveTextContent("Année");
    await u.click(screen.getByRole("radio", { name: "T2" }));
    expect(screen.getByText(/2e trimestre : Déc – Mars/)).toBeInTheDocument();
    expect(screen.queryByText(/Comptez les classes/)).toBeNull();
    await u.click(screen.getAllByLabelText("Plus")[0]);
    expect(screen.getByText(/10 classes en même temps \? Comptez les classes/)).toBeInTheDocument();
  });
});

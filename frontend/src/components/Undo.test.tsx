import { act, fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ClassesPage } from "../pages/Classes";
import { PlacesPage } from "../pages/Places";
import { SportsPage } from "../pages/Sports";
import { TeachersPage } from "../pages/Teachers";
import { className, freeName, levelOf, useStore } from "../store";
import type { Level } from "../types";
import { fixedWs, readyWs, renderAt, setWs } from "../test/utils";
import { Layout } from "./Layout";

const ws = () => useStore.getState().ws;
const s = () => useStore.getState();

describe("annuler", () => {
  it("après une suppression : message, bouton, puis il disparaît seul", async () => {
    setWs(readyWs());
    renderAt(<Layout />);
    expect(screen.getByLabelText("Annuler la dernière action")).toBeDisabled();
    act(() => s().removePlace("p1"));
    expect(screen.getByText(/« Stade » supprimé/)).toBeInTheDocument();
    await userEvent.click(screen.getByText("Annuler"));
    expect(ws()).toEqual(readyWs());
    expect(screen.queryByText(/supprimé/)).toBeNull();
    vi.useFakeTimers();
    act(() => s().removeSport("s1"));
    act(() => void vi.advanceTimersByTime(8100));
    expect(screen.queryByText(/supprimé/)).toBeNull();
    expect(s().past).not.toEqual([]);
  });
  it("Ctrl+Z, sauf dans un champ de texte", () => {
    setWs(readyWs());
    renderAt(<><Layout /><input aria-label="champ" /></>);
    act(() => s().removeLevel("l5"));
    fireEvent.keyDown(screen.getByLabelText("champ"), { key: "z", ctrlKey: true });
    fireEvent.keyDown(document.body, { key: "z" });
    fireEvent.keyDown(document.body, { key: "Z", ctrlKey: true, shiftKey: true });
    fireEvent.keyDown(document.body, { key: "a", ctrlKey: true });
    expect(ws().levels).toHaveLength(1);
    fireEvent.keyDown(document.body, { key: "z", metaKey: true });
    expect(ws().levels).toHaveLength(2);
    act(() => s().undo()); // plus rien à annuler
    expect(ws().levels).toHaveLength(2);
  });
  it("un geste continu compte pour une seule fois, une suppression toujours à part", async () => {
    setWs(readyWs());
    s().updatePlace("p1", { capacity: 3 });
    s().updatePlace("p1", { capacity: 4 });
    expect(s().past).toHaveLength(1);
    s().removePlace("inconnu"); // rien de nommé : pas de message
    expect(s().removed).toBeNull();
    s().removePlace("p1");
    expect(s().past).toHaveLength(2);
    s().undo();
    expect(ws().places[0].capacity).toBe(4);
    s().undo();
    expect(ws().places[0].capacity).toBe(2);
  });
});

describe("renommer sans quitter la page", () => {
  const rename = async (from: string, to: string) => {
    await userEvent.click(screen.getAllByLabelText(`Renommer ${from}`)[0]);
    await userEvent.keyboard(`${to}{Enter}`);
  };
  it("un sport depuis Classes, un lieu depuis Sports et Profs, un prof depuis Lieux", async () => {
    setWs({ ...readyWs(), teachers: [{ id: "x", name: "Alice", placeIds: ["p1"], lessons: [] }] });
    const pages = [[<ClassesPage />, "Foot", "Futsal"], [<SportsPage />, "Stade", "Terrain"], [<TeachersPage />, "Terrain", "Pré"], [<PlacesPage />, "Alice", "Zoé"]] as const;
    for (const [page, from, to] of pages) {
      const { unmount } = renderAt(page);
      await rename(from, to);
      unmount();
    }
    expect([ws().sports[0].name, ws().places[0].name, ws().teachers[0].name]).toEqual(["Futsal", "Pré", "Zoé"]);
    expect(ws().sports[0].placeIds).toEqual(["p1"]); // rien n'est à refaire
  });
  it("une classe, avec les horaires des profs", async () => {
    setWs(fixedWs());
    const first = ws().classes[0];
    renderAt(<ClassesPage />);
    await rename(first.name, "Ma classe");
    expect(ws().classes[0].name).toBe("Ma classe");
  });
});

describe("moins de clics", () => {
  it("ajouter les sports d'un niveau aux autres", async () => {
    const w = readyWs();
    w.sports.push({ id: "s2", name: "Hand", priority: false, barrette: false, placeIds: [] });
    w.levels[0].sportIds = ["s1", "s2"];
    setWs(w);
    renderAt(<ClassesPage />);
    await userEvent.click(screen.getByText("Ajouter ces sports aux autres niveaux"));
    expect(ws().levels.map((l) => l.sportIds)).toEqual([["s1", "s2"], ["s1", "s2"]]);
    expect(screen.queryByText("Ajouter ces sports aux autres niveaux")).toBeNull();
  });
  it("créer le premier sport depuis Sports, prêt à être nommé", async () => {
    renderAt(<SportsPage />);
    await userEvent.click(screen.getByText("Ajouter un sport"));
    await userEvent.keyboard("Judo{Enter}");
    expect(ws().sports.map((x) => x.name)).toEqual(["Judo"]);
  });
  it("noms libres et noms de classes", () => {
    expect(freeName((n) => `Sport ${n}`, ["sport 3", "Foot"])).toBe("Sport 4");
    expect(["6E", "6 e", "6a", "6e", "6eE", "Club"].map(className)).toEqual(["6E", "6 e", "6A", "6e", "6E", "Club"]);
    expect(["1reA", "2nde b", "3 E"].map(className)).toEqual(["1A", "2B", "3E"]);
    const levels = ["6e", "CM1", "2nde", "6e SEGPA"].map((name) => ({ id: name, name })) as Level[];
    expect(["6A", "CM1 B", "2B", "5A", "Club"].map((n) => levelOf(levels, n)?.id)).toEqual(["6e", "CM1", "2nde", undefined, undefined]);
  });
});

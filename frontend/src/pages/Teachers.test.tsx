import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { emptyWorkspace, useStore } from "../store";
import { fixedWs, jsonRes, mockFetch, renderAt, setWs } from "../test/utils";
import { SportsPage } from "./Sports";
import { TeachersPage } from "./Teachers";

const ws = () => useStore.getState().ws;
const files = () => document.querySelector<HTMLInputElement>('input[type="file"]')!;
const column = (id: string) => document.getElementById(`col-${id}`)!;
/** Case (jour, ligne) de la grille d'un prof. */
const cell = (id: string, day: number, row: number) =>
  [...column(id).querySelectorAll<HTMLElement>("[style*='grid-row']")].find(
    (e) => e.style.gridRow === `${row + 2} / span 1` && e.style.gridColumn === String(day + 2),
  )!;

beforeEach(() => useStore.setState({ importReport: null }));

describe("TeachersPage", () => {
  it("importe plusieurs emplois du temps d'un coup et montre le bilan", async () => {
    setWs(emptyWorkspace());
    const f = mockFetch(async () =>
      jsonRes({
        workspace: fixedWs(),
        teachers: [{ id: "t1", name: "Ada", lessons: 2, classes: ["6eA", "5eB"] }],
        ignored: [{ teacher: "Ada", day: "Lundi", time: "13h", text: "AS" }],
        problems: [{ file: "x.xlsx", message: "Fichier Excel illisible." }],
      }),
    );
    renderAt(<TeachersPage />);
    const u = userEvent.setup();
    const click = vi.spyOn(files(), "click");
    await u.click(screen.getByText("Importer leurs emplois du temps"));
    expect(click).toHaveBeenCalled();
    await u.upload(files(), [new File(["a"], "a.xlsx"), new File(["b"], "b.xlsx")]);
    const report = await screen.findByRole("status");
    expect((f.mock.calls[0][1]!.body as FormData).getAll("files")).toHaveLength(2);
    expect(report).toHaveTextContent("1 emploi(s) du temps importé(s)");
    expect(report).toHaveTextContent("Ada · 2 cours : 6eA, 5eB");
    expect(report).toHaveTextContent("Fichier Excel illisible.");
    expect(report).toHaveTextContent("« AS » · Ada, Lundi 13h");
    await u.click(within(report).getByLabelText("Fermer"));
    expect(screen.queryByRole("status")).toBeNull();
    expect(column("t2")).toBeInTheDocument();
  });
  it("import sans aucune classe, puis erreur réseau", async () => {
    setWs(fixedWs());
    mockFetch(async () => jsonRes({ workspace: fixedWs(), teachers: [], ignored: [], problems: [{ file: "a", message: "m" }] }));
    renderAt(<TeachersPage />);
    await userEvent.upload(files(), new File(["a"], "a.xlsx"));
    expect(await screen.findByText("Aucun emploi du temps de prof importé")).toBeInTheDocument();
    mockFetch(async () => jsonRes({ detail: "Cassé" }, 500));
    await userEvent.upload(files(), new File(["a"], "a.xlsx"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Cassé");
  });
  it("ajoute, renomme, supprime un prof et choisit qui fixe les horaires", async () => {
    setWs(emptyWorkspace());
    renderAt(<TeachersPage />);
    const u = userEvent.setup();
    await u.click(screen.getByText("Ajouter un prof"));
    await u.click(screen.getByText("Ajouter un prof"));
    expect(ws().teachers.map((t) => t.name)).toEqual(["Prof 1", "Prof 2"]);
    await u.type(screen.getByDisplayValue("Prof 1"), " bis{Enter}");
    await u.click(screen.getAllByLabelText("Supprimer")[1]);
    expect(ws().teachers.map((t) => t.name)).toEqual(["Prof 1 bis"]);
    await u.click(screen.getByText("Emplois du temps des profs"));
    expect(ws().preferences.scheduling).toBe("fixed");
    expect(screen.getByText("Importez un emploi du temps pour voir la grille.")).toBeInTheDocument();
  });
  it("attribue des lieux à un prof", async () => {
    setWs(fixedWs());
    renderAt(<TeachersPage />);
    const u = userEvent.setup();
    const bob = within(column("t2"));
    expect(bob.getByText("Aucun : il peut aller partout")).toBeInTheDocument();
    await u.click(bob.getByText("Ajouter"));
    await u.click(bob.getByText("Stade"));
    await u.type(bob.getByPlaceholderText("Gymnase, Piscine…"), "Dojo{Enter}");
    expect(ws().teachers[1].placeIds).toEqual(["p1", ws().places[1].id]);
    await u.click(bob.getByLabelText("Retirer Stade"));
    expect(ws().teachers[1].placeIds).toEqual([ws().places[1].id]);
  });
  it("un prof refuse la barrette pour un sport, visible aussi dans Sports, oublié avec le sport", async () => {
    const w = fixedWs();
    const sp = w.sports[0];
    const [prof] = w.teachers;
    setWs(w);
    const { unmount } = renderAt(<TeachersPage />);
    expect(screen.queryByRole("group", { name: "Pas de barrette pour" })).toBeNull();
    act(() => useStore.getState().updateSport(sp.id, { barrette: true }));
    const pill = () => within(within(column(prof.id)).getByRole("group", { name: "Pas de barrette pour" })).getByText(sp.name);
    await userEvent.click(pill());
    expect(pill()).toHaveAttribute("aria-pressed", "true");
    unmount();
    renderAt(<SportsPage />);
    const there = within(within(column(sp.id)).getByRole("group", { name: "Profs qui n'en veulent pas" })).getByText(prof.name);
    expect(there).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(there);
    expect(ws().teachers[0].soloSportIds).toEqual([]);
    await userEvent.click(there);
    act(() => useStore.getState().removeSport(sp.id));
    expect(ws().teachers[0].soloSportIds).toEqual([]);
  });
  it("place les classes à la souris : poser, glisser, retirer", async () => {
    setWs(fixedWs());
    renderAt(<TeachersPage />);
    const u = userEvent.setup();
    expect(cell("t1", 1, 0)).toHaveTextContent("5eB (A)");
    expect(cell("t2", 1, 2)).toHaveTextContent("6eA + 6eB");
    await u.click(screen.getByRole("button", { name: "6eB" }));
    fireEvent.pointerEnter(cell("t1", 1, 2)); // sans clic : rien
    fireEvent.pointerDown(cell("t1", 1, 1));
    fireEvent.pointerEnter(cell("t1", 1, 2));
    fireEvent.pointerUp(window);
    expect(ws().teachers[0].lessons.at(-1)).toEqual({ day: "Mardi", start: 540, end: 660, classIds: ["b"], week: "all" });
    fireEvent.pointerDown(cell("t1", 1, 1));
    fireEvent.pointerUp(window);
    expect(ws().teachers[0].lessons.at(-1)).toMatchObject({ start: 600, end: 660 });
    await u.click(screen.getByRole("button", { name: "6eB" })); // désélectionne : gomme
    expect(screen.getByRole("button", { name: "Effacer" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.pointerDown(cell("t1", 1, 2));
    expect(ws().teachers[0].lessons).toHaveLength(2);
  });
  it("crée une classe dans son niveau, la pose une semaine sur deux, revient à la gomme", async () => {
    setWs(fixedWs());
    renderAt(<TeachersPage />);
    const u = userEvent.setup();
    const input = screen.getByLabelText("Nouvelle classe…");
    await u.type(input, "{Enter}5eC{Enter}");
    expect(ws().classes.at(-1)).toMatchObject({ name: "5eC", levelId: "l5" });
    await u.selectOptions(screen.getByLabelText("Semaine"), "B");
    fireEvent.pointerDown(cell("t1", 1, 0));
    expect(cell("t1", 1, 0)).toHaveTextContent("5eB (A)5eC (B)");
    await u.type(input, "Club{Enter}");
    expect(ws().classes.at(-1)).toMatchObject({ name: "Club", levelId: null });
    await u.click(screen.getByRole("button", { name: "Effacer" }));
    expect(screen.getByRole("button", { name: "Effacer" })).toHaveAttribute("aria-pressed", "true");
  });
});

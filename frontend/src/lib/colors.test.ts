import { describe, expect, it } from "vitest";
import { colorDistance, hexToRgb, placeColor, SWATCHES, TOO_CLOSE, vividColors } from "./colors";

describe("placeColor", () => {
  it("donne des couleurs franches et distinctes", () => {
    const used: string[] = [];
    for (const name of ["Gymnase", "Terrain collège", "Piscine", "Salle de danse", "Stade", "Dojo", "Mur"]) {
      const c = placeColor(name, `id_${name}`, used);
      expect(SWATCHES).toContain(c);
      for (const u of used) expect(colorDistance(c, u)).toBeGreaterThanOrEqual(TOO_CLOSE);
      used.push(c);
    }
  });
  it("les couleurs proposées ne se confondent pas, et le rouge ne tire pas sur l'orange", () => {
    SWATCHES.forEach((a, i) => SWATCHES.slice(i + 1).forEach((b) => expect(`${a} ${b} ${colorDistance(a, b) >= TOO_CLOSE}`).toBe(`${a} ${b} true`)));
    const [, green, blue] = hexToRgb(SWATCHES[0]);
    expect(blue).toBeGreaterThan(green);
  });
  it("rend franches les couleurs ternes, une par lieu, sans toucher celles qui le sont", () => {
    const got = vividColors([{ id: "a", color: "#ff0000" }, { id: "b", color: "#f04040" }, { id: "c", color: SWATCHES[4] }]);
    expect([got[0].color, got[2].color]).toEqual([SWATCHES[0], SWATCHES[4]]);
    expect(new Set(got.map((p) => p.color)).size).toBe(3);
    // plus de lieux que de couleurs : les derniers gardent la leur
    expect(vividColors(Array.from({ length: 20 }, (_, i) => ({ id: `${i}`, color: "#123456" }))).filter((p) => p.color === "#123456")).toHaveLength(20 - SWATCHES.length);
    expect(SWATCHES).not.toContain(placeColor("Mur", "m", SWATCHES)); // toutes prises : une autre, la plus éloignée
  });
  it("est déterministe", () => {
    expect(placeColor("Gymnase", "a", [])).toBe(placeColor("Gymnase", "a", []));
  });
});

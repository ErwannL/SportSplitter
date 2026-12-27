import { describe, expect, it } from "vitest";

// Le thème sombre INVERSE l'échelle des gris (index.css) : `bg-slate-900` y
// devient presque blanc. Un texte posé dessus doit donc s'inverser avec lui
// (`text-slate-50`), jamais rester blanc (`text-on`) — sinon blanc sur blanc.
// Trouvé sur le bouton « Importer un fichier » de Planning.

const sources = import.meta.glob(["../**/*.tsx", "!../**/*.test.tsx"], {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

const css = (import.meta.glob("../index.css", { query: "?raw", import: "default", eager: true }) as Record<string, string>)["../index.css"];

describe("paires de couleurs du thème", () => {
  it("tout texte de teinte foncée a sa version claire en thème sombre", () => {
    const dark = css.slice(css.indexOf(".dark {"), css.indexOf("body {"));
    const used = new Set(Object.values(sources).flatMap((code) => code.match(/(?<=text-)[a-z]+-[6-9]00\b/g) ?? []));
    expect(used.size).toBeGreaterThan(5);
    expect([...used].filter((c) => !dark.includes(`color-${c}:`))).toEqual([]);
  });

  it("lit bien les sources", () => {
    expect(Object.keys(sources)).toContain("../pages/Planning.tsx");
  });

  it("aucun élément ne combine bg-slate-900 et text-on", () => {
    const offenders = Object.entries(sources).flatMap(([file, code]) =>
      (code.match(/className=["'`{][^\n]*/g) ?? [])
        .filter((line) => /\bbg-slate-900\b/.test(line) && /\btext-on\b/.test(line))
        .map((line) => `${file}: ${line.trim()}`),
    );
    expect(offenders).toEqual([]);
  });
});

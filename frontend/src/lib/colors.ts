/**
 * Couleurs des lieux : une couleur par défaut stable (dérivée du nom et de
 * l'identifiant), vive, jamais trop proche du noir ou du blanc, et la plus
 * éloignée possible des couleurs déjà utilisées.
 */

export type RGB = [number, number, number];

/** Hachage FNV-1a 32 bits. */
export function hash(text: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return h >>> 0;
}

export function hslToHex(h: number, s: number, l: number): string {
  const sat = s / 100;
  const lig = l / 100;
  const a = sat * Math.min(lig, 1 - lig);
  const f = (n: number) => {
    const k = (n + h / 30) % 12;
    const c = lig - a * Math.max(-1, Math.min(k - 3, 9 - k, 1));
    return Math.round(c * 255)
      .toString(16)
      .padStart(2, "0");
  };
  return `#${f(0)}${f(8)}${f(4)}`;
}

export function hexToRgb(hex: string): RGB {
  let h = hex.replace("#", "");
  if (h.length === 3) h = [...h].map((c) => c + c).join("");
  const n = parseInt(h.slice(0, 6), 16) || 0;
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/** Distance perceptuelle approchée (« redmean »), de 0 à ~765. */
export function colorDistance(a: string, b: string): number {
  const [r1, g1, b1] = hexToRgb(a);
  const [r2, g2, b2] = hexToRgb(b);
  const rm = (r1 + r2) / 2;
  const dr = r1 - r2;
  const dg = g1 - g2;
  const db = b1 - b2;
  return Math.sqrt((2 + rm / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rm) / 256) * db * db);
}

/** Luminance relative WCAG (0 = noir, 1 = blanc). */
export function luminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** Texte lisible (sombre ou blanc) sur une couleur de fond. */
export function textOn(hex: string): string {
  return luminance(hex) > 0.25 ? "#0f172a" : "#ffffff";
}

export const TOO_CLOSE = 110;

/** L'élément dont la couleur se confond le plus avec celle-ci, s'il y en a un. */
export function closest<T extends { color: string }>(color: string, others: T[]): T | undefined {
  return others
    .filter((o) => colorDistance(color, o.color) < TOO_CLOSE)
    .sort((a, b) => colorDistance(color, a.color) - colorDistance(color, b.color))[0];
}

/** Couleurs franches proposées dans le sélecteur, toutes bien différentes. Le rouge tire un peu vers le bleu : un
    rouge 255-0-0 vire à l'orange sur beaucoup d'écrans. */
export const SWATCHES = [
  "#e6001f", "#ff7a00", "#ffe600", "#a6ff00", "#00c814", "#007a33", "#00e0d0", "#00a2ff", "#0033ff", "#7a00ff", "#ff00d4", "#ff8ac4",
  "#8b4000", "#1f2937",
];

const GOLDEN_ANGLE = 137.508;
export const MIN_LUMINANCE = 0.12;
export const MAX_LUMINANCE = 0.55;

/** Couleur HSL dont la luminosité est corrigée pour rester loin du noir et du blanc. */
export function balanced(h: number, s: number, l: number): string {
  let light = l;
  let c = hslToHex(h, s, light);
  while (luminance(c) < MIN_LUMINANCE && light < 80) c = hslToHex(h, s, (light += 2));
  while (luminance(c) > MAX_LUMINANCE && light > 20) c = hslToHex(h, s, (light -= 2));
  return c;
}

/** Couleur par défaut d'un lieu : une couleur franche encore libre, sinon la plus éloignée des autres. */
export function placeColor(name: string, id: string, existing: string[]): string {
  const seed = hash(`${name.trim().toLowerCase()}|${id}`);
  const free = SWATCHES.map((_, k) => SWATCHES[(seed + k) % SWATCHES.length]).find((c) => !closest(c, existing.map((color) => ({ color }))));
  if (free) return free;
  const base = seed % 360;
  const sat = 88 + (seed % 12); // 88–99 %
  const light = 46 + ((seed >> 8) % 12); // 46–57 % : ni trop sombre ni trop clair
  let best = balanced(base, sat, light);
  let bestScore = -1;
  for (let k = 0; k < 36; k++) {
    const c = balanced((base + k * GOLDEN_ANGLE) % 360, sat, light);
    const score = Math.min(...existing.map((e) => colorDistance(c, e)));
    if (score > bestScore) {
      best = c;
      bestScore = score;
    }
  }
  return best;
}

/** Chaque lieu prend la couleur franche la plus proche de la sienne, une différente pour chacun. */
export function vividColors<T extends { id: string; color: string }>(places: T[]): T[] {
  const pairs = places
    .flatMap((p) => SWATCHES.map((c) => ({ id: p.id, c, d: colorDistance(p.color, c) })))
    .sort((a, b) => a.d - b.d);
  const out = new Map<string, string>();
  const used = new Set<string>();
  for (const { id, c } of pairs) {
    if (out.has(id) || used.has(c)) continue;
    out.set(id, c);
    used.add(c);
  }
  return places.map((p) => ({ ...p, color: out.get(p.id) ?? p.color })); // plus de lieux que de couleurs : la leur
}

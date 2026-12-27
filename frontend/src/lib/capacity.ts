import type { Place } from "../types";

/** Au-delà, on a sans doute saisi un nombre d'élèves (même seuil que le serveur). */
export const MANY_CLASSES = 10;

/** Classes accueillies à cette heure-là, tous sports confondus. */
export const capacityAt = (pl: Place, slot: string) => pl.capacities?.[slot] ?? pl.capacity;

/** Le plus de classes que ce lieu accueille, toutes heures confondues. */
export const mostClasses = (pl: Place) => Math.max(pl.capacity, ...Object.values(pl.capacities ?? {}));

/** Classes à la fois quand elles font ce sport ici. */
export const sportLimit = (pl: Place, sportId: string) => Math.min(mostClasses(pl), pl.sportCapacity?.[sportId] ?? Infinity);

/** Change le nombre de classes d'une case ; revenir au nombre habituel du lieu enlève l'exception. */
export function withCapacityAt(pl: Place, slot: string, count: number): Record<string, number> {
  const { [slot]: _, ...rest } = pl.capacities ?? {};
  return count === pl.capacity ? rest : { ...rest, [slot]: count };
}

/** Change le nombre de classes pour un sport ; le maximum du lieu enlève l'exception. */
export function withSportLimit(pl: Place, sportId: string, count: number): Record<string, number> {
  const { [sportId]: _, ...rest } = pl.sportCapacity ?? {};
  return count >= mostClasses(pl) ? rest : { ...rest, [sportId]: count };
}

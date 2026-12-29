/** Noms des autres éléments de la liste. */
export const otherNames = (list: { id: string; name: string }[], id: string) => list.filter((x) => x.id !== id).map((x) => x.name);

export const norm = (s: string) => s.trim().toLowerCase().replace(/\s+/g, " ");

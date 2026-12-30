/** Ce que montrent les plannings : tout le monde, ou un seul prof, une classe, un lieu. */
export interface Filter {
  kind: "all" | "teacher" | "class" | "place";
  id: string;
}

export const EVERYONE: Filter = { kind: "all", id: "" };

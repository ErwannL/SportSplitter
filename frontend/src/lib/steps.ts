import type { Workspace } from "../types";
import type { Key } from "./i18n";

export type StepKey = "timetable" | "levels" | "sports" | "places" | "teachers";

/** Les étapes de configuration, dans l'ordre : SEULE liste, lue par le menu, le bandeau et le bloc « Configuration ». */
export const STEPS: { to: string; key: StepKey; label: Key; nav: Key }[] = [
  { to: "/", key: "timetable", label: "guide.step1", nav: "nav.planning" },
  { to: "/classes", key: "levels", label: "guide.step2", nav: "nav.classes" },
  { to: "/sports", key: "sports", label: "guide.step3", nav: "nav.sports" },
  { to: "/lieux", key: "places", label: "guide.step4", nav: "nav.places" },
  { to: "/profs", key: "teachers", label: "guide.step5", nav: "nav.teachers" },
];

/** Sans horaires de profs, l'étape Profs est facultative : affichée, mais elle ne bloque pas la génération. */
export const isOptional = (key: StepKey, ws: Workspace) => key === "teachers" && ws.preferences.scheduling !== "fixed";

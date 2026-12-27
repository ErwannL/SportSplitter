import { useRef, useState } from "react";
import { useStore } from "../store";
import { api } from "./api";

/**
 * Import de fichiers Excel : autant d'emplois du temps de profs que voulu, d'un coup. Un fichier seul sans aucune classe
 * est une grille vide (sauf si les horaires viennent déjà des profs : elle ne servirait à rien).
 */
export function useImport() {
  const { applyImport, setTimetable } = useStore();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const handle = async (list: FileList | File[]) => {
    const files = [...list];
    if (!files.length) return;
    setBusy(true);
    setError(null);
    try {
      const { ws } = useStore.getState();
      const res = await api.importTeachers(files, ws);
      const empty = !res.teachers.length && files.length === 1 && ws.preferences.scheduling !== "fixed";
      if (empty) setTimetable(await api.parseTimetable(files[0]));
      else applyImport(res);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };
  const picker = (
    <input ref={input} type="file" multiple accept=".xlsx,.xlsm" className="hidden" onChange={(e) => handle(e.target.files!)} />
  );
  return { busy, error, handle, open: () => input.current?.click(), picker };
}

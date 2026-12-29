import { Undo2 } from "lucide-react";
import { useEffect } from "react";
import { useT } from "../prefs";
import { useStore } from "../store";
import { Button } from "./ui";

const VISIBLE_MS = 8000;

/** Ctrl+Z (ou ⌘Z) annule la dernière action ; dans un champ de texte, il garde son effet habituel. */
export function useUndoKey() {
  const undo = useStore((s) => s.undo);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const typing = (e.target as Element).matches("input:not([type=checkbox]):not([type=color]), textarea, select");
      if (e.key.toLowerCase() !== "z" || !(e.ctrlKey || e.metaKey) || e.shiftKey || typing) return;
      e.preventDefault();
      undo();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [undo]);
}

/** Après une suppression : « X » supprimé, avec un bouton Annuler. */
export function UndoToast() {
  const t = useT();
  const { removed, undo, forgetRemoved, past } = useStore();
  useEffect(() => {
    if (!removed) return;
    const timer = setTimeout(forgetRemoved, VISIBLE_MS);
    return () => clearTimeout(timer);
  }, [removed, past, forgetRemoved]);
  if (!removed) return null;
  return (
    <div role="status" className="fixed bottom-6 left-1/2 z-40 flex -translate-x-1/2 items-center gap-3 rounded-2xl border border-slate-200 bg-white py-2 pl-5 pr-2 text-sm text-slate-700 shadow-xl">
      {t("undo.removed", { name: removed })}
      <Button size="sm" variant="primary" onClick={undo}>
        <Undo2 size={14} /> {t("undo.action")}
      </Button>
    </div>
  );
}

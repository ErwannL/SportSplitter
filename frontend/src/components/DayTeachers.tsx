import { X } from "lucide-react";
import { Link } from "react-router-dom";
import { dayKey } from "../lib/teachers";
import { useT } from "../prefs";
import { useStore } from "../store";
import type { DayTeachersMap } from "../types";
import { SectionLabel } from "./ui";

/** Qui encadre ce sport (ou ce lieu), jour par jour. Un jour vide reste ouvert à tous les profs. */
export function DayTeachers({ value = {}, hint, onChange }: { value?: DayTeachersMap; hint: string; onChange: (v: DayTeachersMap) => void }) {
  const t = useT();
  const { teachers, timetable } = useStore((s) => s.ws);
  const days = timetable?.days ?? ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi"];
  const names = new Map(teachers.map((x) => [x.id, x.name]));
  const idsOf = (day: string) => Object.entries(value).filter(([d]) => dayKey(d) === dayKey(day)).flatMap(([, ids]) => ids);
  const setDay = (day: string, ids: string[]) => {
    const others = Object.fromEntries(Object.entries(value).filter(([d]) => dayKey(d) !== dayKey(day)));
    onChange(ids.length ? { ...others, [day]: ids } : others);
  };

  return (
    <>
      <SectionLabel>{t("days.title")}</SectionLabel>
      {teachers.length === 0 ? (
        <Link to="/profs" className="px-1 text-xs font-medium text-indigo-600 hover:underline">{t("days.noTeacher")}</Link>
      ) : (
        <>
          <p className="px-1 text-xs text-slate-500">{hint}</p>
          <ul className="divide-y divide-slate-100 rounded-xl border border-slate-100">
            {days.map((day) => {
              const ids = idsOf(day).filter((id) => names.has(id));
              return (
                <li key={day} className="flex flex-wrap items-center gap-1 px-2 py-1 text-xs">
                  <span className="w-16 shrink-0 font-medium text-slate-600">{day}</span>
                  {ids.map((id) => (
                    <span key={id} className="flex items-center gap-1 rounded-lg bg-indigo-50 py-0.5 pl-2 pr-1 font-medium text-indigo-700">
                      {names.get(id)}
                      <button aria-label={t("days.remove", { name: names.get(id)!, day })} onClick={() => setDay(day, ids.filter((x) => x !== id))}>
                        <X size={12} />
                      </button>
                    </span>
                  ))}
                  {ids.length < teachers.length && (
                    <select
                      aria-label={t("days.add", { day })}
                      value=""
                      onChange={(e) => setDay(day, [...ids, e.target.value])}
                      className="min-w-0 cursor-pointer rounded-lg border border-dashed border-slate-300 bg-transparent px-1 py-0.5 text-slate-500 outline-none hover:border-indigo-300 hover:text-indigo-600"
                    >
                      <option value="" disabled>{ids.length ? "+" : t("days.anyone")}</option>
                      {teachers.filter((x) => !ids.includes(x.id)).map((x) => (
                        <option key={x.id} value={x.id}>{x.name}</option>
                      ))}
                    </select>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </>
  );
}

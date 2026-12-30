import clsx from "clsx";
import { Fragment } from "react";
import { textOn } from "../lib/colors";
import type { Filter } from "../lib/filter";
import { segmentKey } from "../lib/i18n";
import { byWeek, yearTable, type YearCourse } from "../lib/year";
import { useT } from "../prefs";
import { useStore } from "../store";
import type { Segment, Solution } from "../types";

/** Toute l'année sur un seul tableau : une colonne par prof, une ligne par période, la couleur du lieu.
    Avec `seg`, une seule période : il y a la place d'écrire aussi le lieu. */
export function YearTable({ sol, filter, seg }: { sol: Solution; filter: Filter; seg?: Segment }) {
  const t = useT();
  const { ws } = useStore();
  const { lanes, blocks } = yearTable(ws, sol, filter, seg);
  const { days, rows } = ws.timetable!;
  const weeks = Array.from({ length: sol.weeks }, (_, w) => w);
  const columns = lanes.flatMap((n, day) => Array.from({ length: n }, (_, k) => ({ key: `${day}-${k}`, first: k === 0 })));
  const edge = (first: boolean) => (first ? "border-l-2 border-l-slate-400" : "border-l border-l-slate-200");

  return (
    <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white">
      <table className="w-full border-collapse text-center text-xs" aria-label={t(seg ? segmentKey(seg) : "result.year")}>
        <thead>
          <tr>
            <th scope="col" className="sticky left-0 z-10 bg-white px-2 py-2 text-slate-500">{t("result.time")}</th>
            {days.map((d, i) => lanes[i] > 0 && (
              <th key={d} scope="col" colSpan={lanes[i]} className="border-l-2 border-l-slate-400 bg-slate-100 px-2 py-2 text-sm font-bold uppercase">{d}</th>
            ))}
          </tr>
        </thead>
        {blocks.map((b) => (
          <tbody key={b.row} className="border-t-2 border-t-slate-400">
            <tr>
              <th scope="rowgroup" rowSpan={2 + b.count} className="sticky left-0 z-10 whitespace-nowrap bg-white px-2 text-sm font-bold">
                {rows[b.row].start}<br />–<br />{rows[b.end - 1].end}
              </th>
              {columns.map(({ key, first }) => (
                <td key={key} className={clsx("bg-slate-50 px-1 pt-1.5 font-semibold text-slate-500", edge(first))}>{b.cells.get(key)?.teacher}</td>
              ))}
            </tr>
            <tr>
              {columns.map(({ key, first }) => {
                const c = b.cells.get(key);
                return (
                  <td key={key} className={clsx("bg-slate-50 px-1 pb-1 text-sm font-bold", edge(first))}>
                    {c && byWeek(weeks.map((w) => (c.classes[w] ?? []).join(" + ")))}
                    {c && c.end !== b.end && <div className="text-[10px] font-normal">{rows[b.row].start} – {rows[c.end - 1].end}</div>}
                  </td>
                );
              })}
            </tr>
            {Array.from({ length: b.count }, (_, i) => (
              <tr key={i}>
                {columns.map(({ key, first }) => (
                  <td key={key} className={clsx("h-8 border-t border-t-slate-200 p-0.5", seg ? "min-w-28" : "min-w-24", edge(first))}>
                    {b.cells.has(key) && <Line course={b.cells.get(key)!} index={i} weeks={weeks} detail={!!seg} />}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </div>
  );
}

/** Barrette : avec quelles autres classes. */
function Pals({ names }: { names: string }) {
  const t = useT();
  return names ? <span className="font-medium underline">{t("result.with", { classes: names })}</span> : null;
}

/** Une période : le sport sur la couleur du lieu ; deux moitiés si la semaine A et la semaine B diffèrent. */
function Line({ course, index, weeks, detail }: { course: YearCourse; index: number; weeks: number[]; detail: boolean }) {
  const lines = weeks.map((w) => course.lines[w]?.[index]);
  const same = new Set(lines.map((x) => x && `${x.sport}|${x.place.id}`)).size === 1;
  return (
    <Fragment>
      {(same ? lines.slice(0, 1) : lines).map((x, w) => x && (
        <div
          key={w}
          className="flex min-h-7 flex-col items-center justify-center px-1 py-0.5 text-[11px] font-semibold leading-tight first:rounded-t last:rounded-b"
          style={{ background: x.place.color, color: textOn(x.place.color) }}
          title={[course.classes[w].join(" + "), x.sport, x.place.name].join(" · ")}
        >
          <span>{!same && <span className="opacity-80">{"AB"[w]} </span>}{x.sport}</span>
          {detail && <span className="font-medium">{x.place.name}</span>}
          <Pals names={byWeek((same ? lines : [x]).map((l) => l!.pals.join(", ")))} />
        </div>
      ))}
    </Fragment>
  );
}

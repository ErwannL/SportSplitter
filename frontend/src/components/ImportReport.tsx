import { AlertCircle, CheckCircle2, X } from "lucide-react";
import { useT } from "../prefs";
import { useStore } from "../store";
import { IconButton } from "./ui";

/** Bilan du dernier import : ce qui a été lu chez chaque prof, ce qui a été ignoré, les fichiers illisibles. */
export function ImportReport() {
  const t = useT();
  const { importReport: report, closeReport } = useStore();
  if (!report) return null;
  const count = report.teachers.length;
  return (
    <section role="status" className="mb-6 rounded-2xl border border-slate-200 bg-white p-4 text-sm shadow-sm">
      <div className="flex items-center gap-2">
        {count ? <CheckCircle2 size={18} className="text-emerald-500" /> : <AlertCircle size={18} className="text-rose-600" />}
        <h2 className="flex-1 font-semibold">{count ? t("report.title", { count }) : t("report.none")}</h2>
        <IconButton label={t("common.close")} onClick={closeReport}><X size={16} /></IconButton>
      </div>
      {count > 0 && <p className="mt-1 text-slate-500">{t("report.next")}</p>}
      <ul className="mt-2 grid gap-x-6 gap-y-1 lg:grid-cols-2">
        {report.teachers.map((x) => (
          <li key={x.id}>
            <b className="font-semibold">{x.name}</b> · {t("report.line", { lessons: x.lessons, classes: x.classes.join(", ") })}
          </li>
        ))}
      </ul>
      {report.problems.length > 0 && (
        <ul className="mt-3 space-y-1 text-rose-700">
          {report.problems.map((p, i) => (
            <li key={i}><b className="font-semibold">{p.file}</b> · {p.message}</li>
          ))}
        </ul>
      )}
      {report.ignored.length > 0 && (
        <details className="mt-3 text-slate-500">
          <summary className="cursor-pointer">{t("report.ignored")} {report.ignored.length}</summary>
          <ul className="mt-1 max-h-40 overflow-y-auto">
            {report.ignored.map((x, i) => (
              <li key={i}>« {x.text} » · {x.teacher}, {x.day} {x.time}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

import clsx from "clsx";
import {
  AlertCircle, CheckCircle2, ChevronLeft, ChevronRight, Circle, CircleAlert, Download, FileSpreadsheet, RefreshCw,
  Send, Shuffle, Snowflake, Upload, X,
} from "lucide-react";
import { LogoLoader } from "../components/Logo";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { textOn } from "../lib/colors";
import { EVERYONE, type Filter } from "../lib/filter";
import { periodKey, segmentKey, translateCode, translateFix } from "../lib/i18n";
import { usePrefs, useT } from "../prefs";
import { IssueItem } from "../components/IssueList";
import { TimetableGrid } from "../components/TimetableGrid";
import { YearTable } from "../components/YearTable";
import { Button, IconButton, PageHeader, Segmented } from "../components/ui";
import { ImportReport } from "../components/ImportReport";
import { api } from "../lib/api";
import { useImport } from "../lib/importing";
import { gridStep, STEPS, type Step } from "../lib/grid";
import { isOptional, STEPS as PAGES } from "../lib/steps";
import { lessonsAt } from "../lib/teachers";
import { MODE_PERIODS, PERIODS, SEGMENT_HINT, SEGMENTS } from "../lib/periods";
import { isReady, readiness, targetLink } from "../lib/readiness";
import { starred } from "../lib/year";
import { useStore } from "../store";
import type { Cell, Segment, Solution, Workspace } from "../types";

export function PlanningPage() {
  const { ws, result } = useStore();
  if (!ws.timetable) return <ImportHero />;
  return result && result.solutions.length > 0 ? <ResultView /> : <SetupView />;
}

function ImportHero() {
  const t = useT();
  const saturday = useStore((st) => st.ws.preferences.saturday);
  const imp = useImport();
  const [over, setOver] = useState(false);
  return (
    <>
      <PageHeader step={1} title={t("planning.title")} subtitle={t("planning.subtitle.import")} />
      <ImportReport />
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          imp.handle(e.dataTransfer.files);
        }}
        className={clsx(
          "flex flex-col items-center justify-center rounded-3xl border-2 border-dashed px-6 py-24 transition",
          over ? "border-indigo-400 bg-indigo-50" : "border-slate-300 bg-white",
        )}
      >
        {imp.picker}
        <button
          onClick={imp.open}
          disabled={imp.busy}
          className="flex items-center gap-5 rounded-full bg-slate-900 py-5 pl-8 pr-12 text-2xl font-medium text-slate-50 shadow-xl shadow-slate-900/20 transition hover:scale-[1.02] hover:bg-indigo-600 disabled:opacity-70"
        >
          {imp.busy ? <LogoLoader size={34} /> : <Upload size={34} />}
          {t("planning.import")}
        </button>
        <p className="mt-5 text-sm text-slate-500">{t("planning.drop")}</p>
        <p className="mt-2 max-w-xl text-center text-sm text-slate-500">{t("planning.importHint")}</p>
        <a href={api.teachersTemplateUrl} className="mt-6 flex items-center gap-2 text-sm font-medium text-indigo-600 hover:underline">
          <FileSpreadsheet size={16} /> {t("planning.templateTeachers")}
        </a>
        <a href={`${api.templateUrl}${saturday ? "?saturday=true" : ""}`} className="mt-3 flex items-center gap-2 text-sm font-medium text-indigo-600 hover:underline">
          <FileSpreadsheet size={16} /> {t("planning.template")}
        </a>
        <a href={`${api.templateUrl}?quarters=true${saturday ? "&saturday=true" : ""}`} className="mt-3 flex items-center gap-2 text-sm font-medium text-indigo-600 hover:underline">
          <FileSpreadsheet size={16} /> {t("planning.templateQuarters")}
        </a>
        {imp.error && <ErrorBox text={imp.error} />}
      </div>
    </>
  );
}

function ErrorBox({ text }: { text: string }) {
  return (
    <div className="mt-6 flex items-center gap-2 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-700">
      <AlertCircle size={16} /> {text}
    </div>
  );
}

function SetupView() {
  const t = useT();
  const lang = usePrefs((p) => p.lang);
  const { ws, setResult, setStep, setTimetable } = useStore();
  const last = useStore((st) => st.lastIssues);
  const status = readiness(ws);
  const ready = isReady(status);
  const imp = useImport();
  const fixed = ws.preferences.scheduling === "fixed";
  const classNames = new Map(ws.classes.map((c) => [c.id, c.name]));
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // ouvrir un bloc fusionné le redécoupe en créneaux séparés
  const toggle = (cell: Cell) =>
    setTimetable({
      ...ws.timetable!,
      cells: ws.timetable!.cells.flatMap((c) =>
        c.day !== cell.day || c.row !== cell.row
          ? [c]
          : c.closed && c.rowSpan > 1
            ? Array.from({ length: c.rowSpan }, (_, k) => ({ ...c, row: c.row + k, rowSpan: 1, closed: false }))
            : [{ ...c, closed: !c.closed }],
      ),
    });

  const generate = async () => {
    setLoading(true);
    setError(null);
    try {
      setResult(await api.solve(ws));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  // « Relancer la génération » depuis un autre onglet : /?run=1
  const [params, setParams] = useSearchParams();
  const started = useRef(false);
  useEffect(() => {
    if (params.get("run") !== "1" || started.current) return;
    started.current = true;
    setParams({}, { replace: true });
    if (ready) void generate();
  });

  return (
    <>
      <PageHeader
        step={ready ? 6 : 1}
        title={t("planning.title")}
        subtitle={t(ready ? "planning.subtitle.ready" : "planning.subtitle.todo")}
        actions={
          <>
            {imp.picker}
            {!fixed && <span className="flex items-center gap-2 rounded-xl bg-white px-3 text-sm text-slate-500 ring-1 ring-slate-200">
              <FileSpreadsheet size={16} className="text-emerald-600" /> {ws.timetable!.fileName || t("planning.defaultFile")}
            </span>}
            <Button onClick={imp.open} disabled={imp.busy}>
              <RefreshCw size={16} /> {t(fixed ? "planning.addTeachers" : "planning.replace")}
            </Button>
            {!fixed && (
              <IconButton label={t("planning.remove")} onClick={() => setTimetable(null)} className="h-10 w-10">
                <X size={18} />
              </IconButton>
            )}
          </>
        }
      />
      {imp.error && <ErrorBox text={imp.error} />}
      <ImportReport />

      <div className="grid gap-6 xl:grid-cols-[1fr_20rem]">
        <div className="relative">
          {!fixed && (
            <div className="mb-3 flex flex-wrap items-center gap-3 text-sm text-slate-600">
              {t("planning.step")}
              <div className="w-80">
                <Segmented<Step>
                  value={gridStep(ws.timetable!.rows) as Step}
                  onChange={setStep}
                  options={STEPS.map((value) => ({ value, label: t(`planning.step${value}`) }))}
                />
              </div>
            </div>
          )}
          <TimetableGrid
            timetable={ws.timetable!}
            dim={loading}
            cellClassName={(c) => (fixed ? undefined : c.closed ? "cursor-pointer" : "cursor-pointer hover:bg-indigo-50/60")}
            onCellPointerDown={fixed ? undefined : toggle}
            onClosedPointerDown={fixed ? undefined : toggle}
            renderCell={(c) =>
              c.closed ? (
                <span className="flex h-full items-center justify-center text-[11px] font-medium uppercase tracking-wider text-slate-400">{t("planning.closed")}</span>
              ) : fixed ? (
                <ul className="space-y-0.5 p-1 text-xs">
                  {ws.teachers.flatMap((x) =>
                    lessonsAt(ws.timetable!, x, c.day, c.row).map((l, i) => (
                      <li key={`${x.id}${i}`} className="truncate rounded bg-slate-100 px-1.5 py-0.5">
                        <b className="font-semibold">{l.classIds.map((id) => classNames.get(id)).join(" + ")}</b>
                        {l.week !== "all" && ` (${l.week})`} · {x.name}
                      </li>
                    )),
                  )}
                </ul>
              ) : null
            }
          />
          <p className="mt-2 text-xs text-slate-500">{t(fixed ? "planning.gridHintFixed" : "planning.gridHint")}</p>
          {loading && (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-4">
              <LogoLoader size={72} />
              <span className="rounded-full bg-white px-4 py-1.5 text-sm font-medium text-slate-600 shadow">{t("planning.searching")}</span>
            </div>
          )}
        </div>

        <aside className="flex flex-col gap-4">
          <div className="rounded-2xl border border-slate-200 bg-white p-5">
            <h3 className="mb-3 font-semibold">{t("planning.config")}</h3>
            <ul className="space-y-2 text-sm">
              {PAGES.map(({ key, nav, to }) => {
                const ok = status[key];
                const optional = !ok && isOptional(key, ws);
                const Icon = ok ? CheckCircle2 : optional ? Circle : CircleAlert;
                return (
                  <li key={key}>
                    <Link to={to} className="flex items-center gap-2 rounded-lg px-2 py-1.5 hover:bg-slate-50">
                      <Icon size={18} className={ok ? "text-emerald-500" : optional ? "text-slate-400" : "text-amber-500"} />
                      <span className={ok || optional ? "text-slate-700" : "font-medium text-slate-900"}>
                        {t(key === "timetable" ? "planning.title" : nav)}
                      </span>
                      {optional && <span className="ml-auto text-xs text-slate-500">{t("planning.optional")}</span>}
                    </Link>
                  </li>
                );
              })}
            </ul>
            {status.problems.length > 0 && (
              <ul className="mt-4 max-h-72 space-y-2 overflow-auto border-t border-slate-100 pt-3">
                {status.problems.map((p, k) => (
                  <IssueItem
                    key={k}
                    to={targetLink(p.targetType, p.target, ws)}
                    message={t(p.key, p.params)}
                    fix={translateFix(lang, p.key, p.params)}
                  />
                ))}
              </ul>
            )}
          </div>
          {last && (
            <div className="rounded-2xl border border-rose-200 bg-white p-5 shadow-sm">
              <h3 className="mb-1 flex items-center gap-2 font-semibold text-rose-600"><AlertCircle size={18} /> {t("planning.none")}</h3>
              <p className="mb-3 text-xs text-slate-500">{t("planning.noneHint")}</p>
              {last.stale && <p className="mb-3 rounded-lg bg-amber-50 px-2 py-1 text-xs text-amber-700">{t("issues.stale")}</p>}
              <ul className="-mr-2 max-h-[26rem] space-y-2 overflow-y-auto pr-2">
                {[...last.issues].sort((a, b) => (a.severity === b.severity ? 0 : a.severity === "error" ? -1 : 1)).map((i, k) => (
                  <IssueItem
                    key={k}
                    to={targetLink(i.targetType, i.target, ws)}
                    message={translateCode(lang, i.code, i.params, i.message)}
                    fix={translateFix(lang, i.code, i.params)}
                    warning={i.severity === "warning"}
                  />
                ))}
              </ul>
            </div>
          )}
          {error && <ErrorBox text={error} />}
        </aside>
      </div>

      <div className="pointer-events-none sticky bottom-4 z-10 mt-8 flex justify-center">
        <button
          onClick={generate}
          disabled={!ready || loading}
          title={t(ready ? "planning.generate" : "planning.generateLocked")}
          className="group pointer-events-auto flex h-16 items-center gap-3 rounded-full bg-indigo-600 px-8 text-lg font-semibold text-on shadow-xl shadow-indigo-600/30 transition hover:scale-[1.03] hover:bg-indigo-500 disabled:scale-100 disabled:bg-slate-300 disabled:shadow-none"
        >
          {loading ? <LogoLoader size={24} /> : <Send className="transition group-hover:translate-x-0.5 group-hover:-translate-y-0.5" />}
          {t("planning.generate")}
        </button>
      </div>
    </>
  );
}

interface SlotItem {
  /** classe (6A) ou, sans emplois du temps de profs, niveau */
  level: string;
  teacher: string;
  day: number;
  row: number;
  sport: string;
  place: string;
  color: string;
  outdoor: boolean;
  first: boolean;
  time: string;
}

/** Tous les cours d'un segment et d'une semaine du cycle commun : qui, quoi, où, quand (triés par jour et heure). */
export function slotItems(ws: Workspace, sol: Solution, seg: Segment, week: number, filter = EVERYONE): (SlotItem & { span: number })[] {
  const byId = <T extends { id: string }>(list: T[]) => new Map(list.map((x) => [x.id, x]));
  const [sports, places, levels, classes, teachers] = [byId(ws.sports), byId(ws.places), byId(ws.levels), byId(ws.classes), byId(ws.teachers)];
  const rows = ws.timetable!.rows;
  const out: (SlotItem & { span: number })[] = [];
  for (const a of sol.assignments) {
    const lv = levels.get(a.levelId);
    // emplois du temps des profs : semaines A et B ; sinon le cycle du niveau
    const cycle = ws.preferences.scheduling === "fixed" ? sol.weeks : lv?.cycle.length;
    if (!lv || !cycle || !PERIODS[a.period].includes(seg) || week % cycle !== a.week) continue;
    for (const p of a.placements) {
      const ids = p.teacherIds ?? [];
      const target = { all: true, teacher: ids.includes(filter.id), class: (a.classId ?? a.levelId) === filter.id, place: p.placeId === filter.id };
      if (!target[filter.kind]) continue;
      const pl = places.get(p.placeId);
      out.push({
        level: (a.classId && classes.get(a.classId)?.name) || lv.name,
        teacher: ids.map((id) => teachers.get(id)?.name ?? "?").join(", "),
        sport: starred(a, sports.get(a.sportId)?.name ?? "?"),
        place: pl?.name ?? "?",
        color: pl?.color ?? "#94a3b8",
        outdoor: !!pl?.outdoor,
        first: true,
        time: `${rows[a.row]?.start ?? ""} – ${rows[a.row + a.span - 1]?.end ?? ""}`,
        day: a.day,
        row: a.row,
        span: a.span,
      });
    }
  }
  return out.sort((x, y) => x.day - y.day || x.row - y.row || x.teacher.localeCompare(y.teacher) || x.level.localeCompare(y.level));
}

/** Contenu de chaque case (jour-ligne). */
export function slotContents(ws: Workspace, sol: Solution, seg: Segment, week: number, filter = EVERYONE) {
  const bySlot = new Map<string, SlotItem[]>();
  for (const { span, ...item } of slotItems(ws, sol, seg, week, filter)) {
    for (let r = item.row; r < item.row + span; r++) {
      const id = `${item.day}-${r}`;
      bySlot.set(id, [...(bySlot.get(id) ?? []), { ...item, first: r === item.row }]);
    }
  }
  return bySlot;
}

function ResultView() {
  const t = useT();
  const lang = usePrefs((p) => p.lang);
  const { ws, result, setResult } = useStore();
  const [idx, setIdx] = useState(0);
  const [seg, setSeg] = useState<Segment>("Q1");
  const [week, setWeek] = useState(0);
  const [menu, setMenu] = useState(false);
  const [menuLeft, setMenuLeft] = useState(true);
  const [busy, setBusy] = useState(false);
  const sols = result!.solutions;
  const warnings = result!.issues.filter((i) => i.severity === "warning" && i.code !== "relaxed");
  const sol = sols[Math.min(idx, sols.length - 1)];
  const [filter, setFilter] = useState<Filter>(EVERYONE);
  const contents = slotContents(ws, sol, seg, week % sol.weeks, filter);
  const listed = slotItems(ws, sol, seg, week % sol.weeks, filter);
  const winter = new Set(ws.settings.winterSegments);
  const fixed = ws.preferences.scheduling === "fixed";
  // horaires fixés par les profs : toute l'année d'un coup, ou période par période
  const [view, setView] = useState<"year" | "period">("year");
  const year = fixed && view === "year";
  // une ligne par classe nommée, sinon une par niveau
  const levelOf = new Map(ws.levels.map((l) => [l.id, l]));
  const named = ws.classes.some((c) => sol.plan[c.id]);
  const planned = [...ws.classes.map((c) => ({ id: c.id, name: c.name, level: levelOf.get(c.levelId ?? "") })), ...ws.levels.map((l) => ({ id: l.id, name: l.name, level: l }))]
    .flatMap((x) => (x.level && sol.plan[x.id] ? [{ ...x, mode: x.level.mode }] : []));
  const columns = Math.max(3, ...planned.map((x) => MODE_PERIODS[x.mode].length));
  const groups = [
    { kind: "teacher", label: t("result.teachers"), list: ws.teachers },
    { kind: "class", label: t("result.classes"), list: planned },
    { kind: "place", label: t("result.places"), list: ws.places },
  ] as const;

  const [exportError, setExportError] = useState(false);
  const exportSols = async (list: Solution[]) => {
    setMenu(false);
    setBusy(true);
    try {
      await api.exportSolutions(ws, list, lang);
      setExportError(false);
    } catch {
      setExportError(true);
    } finally {
      setBusy(false);
    }
  };

  const weekPicker = sol.weeks > 1 && (
      <div className="flex flex-wrap items-center gap-1 rounded-xl bg-slate-100 p-1" title={t("result.weeksHint", { n: sol.weeks })}>
        {Array.from({ length: sol.weeks }, (_, w) => (
          <button
            key={w}
            onClick={() => setWeek(w)}
            aria-pressed={week % sol.weeks === w}
            className={clsx(
              "rounded-lg px-2.5 py-1 text-xs font-medium transition",
              week % sol.weeks === w ? "bg-white text-indigo-700 shadow-sm" : "text-slate-500 hover:text-slate-800",
            )}
          >
            {t("result.week", { w: fixed ? "AB"[w] : w + 1 })}
          </button>
        ))}
      </div>
    );

  return (
    <>
      <PageHeader
        step={6}
        title={t("result.title")}
        subtitle={t("result.subtitle", { count: `${result!.totalFound}${result!.truncated ? "+" : ""}` })}
        actions={
          <Button onClick={() => setResult(null)}>
            <ChevronLeft size={16} /> {t("result.back")}
          </Button>
        }
      />

      {result!.status === "relaxed" && (
        <div className="mb-4 flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <Snowflake size={18} className="mt-0.5 shrink-0" />
          <div>
            <b>{t("result.relaxed")}</b> {t("result.relaxedHint")}
            <ul className="mt-1 list-disc pl-5">
              {sol.violations.map((v, i) => (
                <li key={i}>
                  {translateCode(lang, v.rule, v.params, v.message)}
                  {v.rule === "other_sport" && (
                    <Link to={`/sports?focus=${v.sportId}`} className="ml-1 font-semibold underline">{t("result.chooseBackup")}</Link>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {warnings.length > 0 && (
        <details className="mb-4 rounded-2xl border border-amber-200 bg-white px-4 py-3 text-sm shadow-sm">
          <summary className="cursor-pointer font-medium text-amber-700">{t("result.warnings", { count: warnings.length })}</summary>
          <p className="mt-1 mb-2 text-xs text-slate-500">{t("result.warningsHint")}</p>
          <ul className="grid max-h-72 gap-2 overflow-y-auto lg:grid-cols-2">
            {warnings.map((i, k) => (
              <IssueItem
                key={k}
                warning
                to={targetLink(i.targetType, i.target, ws)}
                message={translateCode(lang, i.code, i.params, i.message)}
                fix={translateFix(lang, i.code, i.params)}
              />
            ))}
          </ul>
        </details>
      )}

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-1 rounded-xl border border-slate-200 bg-white p-1">
          <IconButton label={t("result.prev")} onClick={() => setIdx((i) => (i - 1 + sols.length) % sols.length)}>
            <ChevronLeft size={18} />
          </IconButton>
          <span className="min-w-28 text-center text-sm font-medium">
            {t("result.solution")} {idx + 1} <span className="text-slate-400">/ {sols.length}</span>
          </span>
          <IconButton label={t("result.next")} onClick={() => setIdx((i) => (i + 1) % sols.length)}>
            <ChevronRight size={18} />
          </IconButton>
          <IconButton label={t("result.random")} onClick={() => setIdx(Math.floor(Math.random() * sols.length))}>
            <Shuffle size={16} />
          </IconButton>
        </div>

        {fixed && (
          <div className="w-64">
            <Segmented
              value={view}
              onChange={setView}
              options={[
                { value: "year", label: t("result.year") },
                { value: "period", label: t("result.byPeriod") },
              ]}
            />
          </div>
        )}

        {!year && <div className="flex rounded-xl bg-slate-100 p-1">
          {SEGMENTS.map((s) => (
            <button
              key={s}
              onClick={() => setSeg(s)}
              className={clsx(
                "flex flex-col items-center rounded-lg px-4 py-1 transition",
                seg === s ? "bg-white text-indigo-700 shadow-sm" : "text-slate-500 hover:text-slate-800",
              )}
            >
              <span className="flex items-center gap-1 text-sm font-medium">
                {winter.has(s) && <Snowflake size={12} className="text-sky-500" />}
                {t(segmentKey(s))}
              </span>
              <span className="text-[10px] uppercase tracking-wider opacity-70">{SEGMENT_HINT[s]}</span>
            </button>
          ))}
        </div>}

        {!fixed && weekPicker}

        <label className="ml-auto flex items-center gap-2 text-sm text-slate-600">
          {t("result.show")}
          <select
            value={`${filter.kind}:${filter.id}`}
            onChange={(e) => {
              const [kind, id] = e.target.value.split(":");
              setFilter({ kind: kind as Filter["kind"], id });
            }}
            className="h-10 max-w-56 rounded-xl border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700"
          >
            <option value="all:">{t("result.everyone")}</option>
            {groups.filter((g) => g.list.length).map((g) => (
              <optgroup key={g.kind} label={g.label}>
                {g.list.map((x) => (
                  <option key={x.id} value={`${g.kind}:${x.id}`}>{x.name}</option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>

        <div className="relative">
          <Button
            variant="primary"
            onClick={(e) => {
              // le bouton passe à gauche sur un petit écran : le menu s'ouvre du côté où il y a la place
              setMenuLeft(window.innerWidth - e.currentTarget.getBoundingClientRect().left >= 280);
              setMenu((m) => !m);
            }}
            disabled={busy}
          >
            {busy ? <LogoLoader size={16} /> : <Download size={16} />} {t("result.download")}
          </Button>
          {menu && (
            <div className={clsx("absolute z-20 mt-2 w-64 rounded-xl border border-slate-200 bg-white p-1 shadow-xl", menuLeft ? "left-0" : "right-0")}>
              <MenuItem onClick={() => exportSols([sols[0]])} title={t("result.best")} sub={`${t("result.solution")} 1`} />
              <MenuItem onClick={() => exportSols([sol])} title={t("result.current")} sub={`${t("result.solution")} ${idx + 1}`} />
              <MenuItem onClick={() => exportSols(sols)} title={t("result.all")} sub={t("result.allSub", { count: sols.length })} />
            </div>
          )}
        </div>
      </div>

      {exportError && <ErrorBox text={t("error.export")} />}
      {fixed && (
        <>
          <YearTable sol={sol} filter={filter} seg={year ? undefined : seg} />
          <p className="mt-2 px-1 text-xs text-slate-500">{t(year ? "result.yearHint" : "result.periodHint")}</p>
        </>
      )}
      {!fixed && <TimetableGrid
        timetable={ws.timetable!}
        renderCell={(_, id) => {
          const items = contents.get(id) ?? [];
          return (
            <div className="flex h-full flex-col gap-1 p-1">
              {items.map((it, i) => (
                <div
                  key={i}
                  className={clsx("flex-1 rounded-lg px-2 py-1 text-xs leading-tight", !it.first && "opacity-80")}
                  style={{ background: it.color, color: textOn(it.color) }}
                  title={[it.level, it.sport, it.place, it.teacher, it.time].filter(Boolean).join(" · ")}
                >
                  <div className="font-semibold">
                    {it.level}
                  </div>
                  {it.first && (
                    <>
                      {it.teacher && <div className="font-medium">{it.teacher}</div>}
                      <div>{it.sport}</div>
                      <div className="flex items-center gap-1 opacity-80">
                        {it.outdoor && winter.has(seg) && <Snowflake size={10} />} {it.place}
                      </div>
                    </>
                  )}
                </div>
              ))}
            </div>
          );
        }}
      />}

      {!ws.teachers.length && (
        <p className="mt-4 rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm text-indigo-800">
          {t("result.addTeachers")} <Link to="/profs" className="font-semibold underline">{t("nav.teachers")}</Link>
        </p>
      )}
      {!year && ws.teachers.length > 0 && (
        <section className="mt-6 overflow-hidden rounded-2xl border border-slate-200 bg-white">
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
            <h2 className="font-semibold">{t("result.who")} · {t(segmentKey(seg))}</h2>
            {fixed && weekPicker}
          </div>
          <div className="max-h-[32rem] overflow-auto">
            <table className="w-full text-sm" aria-label={t("result.who")}>
              <thead className="sticky top-0 bg-slate-50 text-left text-xs text-slate-500">
                <tr>
                  {(["day", "time", "teacher", "class", "sport", "place"] as const).map((k) => (
                    <th key={k} scope="col" className="px-4 py-2 font-semibold">{t(`result.${k}`)}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {listed.map((it, i) => (
                  <tr key={i}>
                    <td className="px-4 py-2">{ws.timetable!.days[it.day]}</td>
                    <td className="whitespace-nowrap px-4 py-2 tabular-nums">{it.time}</td>
                    <td className="px-4 py-2 font-medium">{it.teacher || t("result.nobody")}</td>
                    <td className="px-4 py-2 font-medium">{it.level}</td>
                    <td className="px-4 py-2">{it.sport}</td>
                    <td className="px-4 py-2">
                      <span className="mr-2 inline-block h-2.5 w-2.5 rounded-full" style={{ background: it.color }} />
                      {it.place}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-[1fr_18rem]">
        <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">{t(named ? "result.class" : "result.level")}</th>
                {Array.from({ length: columns }, (_, i) => i + 1).map((n) => (
                  <th key={n} className="px-4 py-3">{t("result.period", { n })}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {planned.map((l) => (
                <tr key={l.id}>
                  <td className="px-4 py-2.5 font-medium">
                    {l.name} <span className="ml-1 whitespace-nowrap text-xs text-slate-400">{t(`mode.${l.mode}`)}</span>
                  </td>
                  {Array.from({ length: columns }, (_, i) => {
                    const p = MODE_PERIODS[l.mode][i];
                    const names = ((p && sol.plan[l.id][p]) || []).map((id) => ws.sports.find((s) => s.id === id)?.name).filter(Boolean);
                    return (
                      <td key={i} className="px-4 py-2.5" title={p ? t(periodKey(p)) : ""}>
                        {names.length ? names.join(" + ") : <span className="text-slate-300">—</span>}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">{t("result.places")}</h3>
          <ul className="space-y-1.5 text-sm">
            {ws.places.map((p) => (
              <li key={p.id} className="flex items-center gap-2">
                <span className="h-3 w-3 rounded-full" style={{ background: p.color }} />
                {p.name}
                {p.outdoor && <span className="text-xs text-slate-400">{t("result.outdoor")}</span>}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </>
  );
}

function MenuItem({ title, sub, onClick }: { title: string; sub: string; onClick: () => void }) {
  return (
    <button onClick={onClick} className="block w-full rounded-lg px-3 py-2 text-left hover:bg-slate-50">
      <div className="text-sm font-medium">{title}</div>
      <div className="text-xs text-slate-500">{sub}</div>
    </button>
  );
}

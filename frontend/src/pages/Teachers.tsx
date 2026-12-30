import clsx from "clsx";
import { Eraser, FileSpreadsheet, Upload, UsersRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ImportReport } from "../components/ImportReport";
import { TabIssues } from "../components/IssueList";
import { fmtDuration } from "../components/RhythmEditor";
import { TimetableGrid } from "../components/TimetableGrid";
import { AddColumn, AddPicker, Board, Button, Chip, Column, EmptyState, PageHeader, Pills, SectionLabel, Segmented, StickyBar } from "../components/ui";
import { api } from "../lib/api";
import { useImport } from "../lib/importing";
import { lessonsAt, paintLesson, weeklyMinutes } from "../lib/teachers";
import { otherNames } from "../lib/text";
import { useT } from "../prefs";
import { className, freeName, useStore } from "../store";
import type { Lesson, LessonWeek, Preferences, Teacher } from "../types";

/** Pinceau : les classes choisies et la semaine ; aucune classe = effacer. */
interface Brush {
  classIds: string[];
  week: LessonWeek;
}

export function TeachersPage() {
  const t = useT();
  const s = useStore();
  const { ws } = s;
  const imp = useImport();
  const fixed = ws.preferences.scheduling === "fixed";
  const paired = ws.sports.filter((x) => x.barrette);
  const [brush, setBrush] = useState<Brush>({ classIds: [], week: "all" });
  const [fresh, setFresh] = useState("");
  const add = () => setFresh(s.addTeacher(freeName((n) => t("teachers.defaultName", { n }), ws.teachers.map((x) => x.name))));

  return (
    <>
      <PageHeader
        step={5}
        title={t("teachers.title")}
        subtitle={t("teachers.subtitle")}
        actions={
          <>
            {imp.picker}
            <a href={api.teachersTemplateUrl} className="flex h-10 items-center gap-2 rounded-xl px-3 text-sm font-medium text-indigo-600 hover:underline">
              <FileSpreadsheet size={16} /> {t("planning.templateTeachers")}
            </a>
            <Button variant="primary" onClick={imp.open} disabled={imp.busy}>
              <Upload size={16} /> {t("teachers.import")}
            </Button>
          </>
        }
      />
      {imp.error && <p role="alert" className="mb-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-700">{imp.error}</p>}
      <ImportReport />
      <TabIssues types={["teacher"]} />

      <section className="mb-6 flex flex-wrap items-center gap-x-6 gap-y-2 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-sm">
        <h2 className="text-sm font-semibold">{t("teachers.scheduling")}</h2>
        <div className="w-96 max-w-full">
          <Segmented<Preferences["scheduling"]>
            value={ws.preferences.scheduling}
            onChange={(scheduling) => s.updatePreferences({ scheduling })}
            options={[
              { value: "fixed", label: t("teachers.fixed") },
              { value: "auto", label: t("teachers.auto") },
            ]}
          />
        </div>
        <p className="flex-1 text-sm text-slate-500">{t(fixed ? "teachers.fixedHint" : "teachers.autoHint")}</p>
      </section>

      {ws.teachers.length === 0 ? (
        <EmptyState
          icon={<UsersRound />}
          title={t("teachers.empty")}
          text={t("teachers.emptyText")}
          action={<Button onClick={add}>{t("teachers.add")}</Button>}
        />
      ) : (
        <>
          {fixed && ws.timetable && <ClassBrush brush={brush} onChange={setBrush} />}
          <Board>
            {ws.teachers.map((teacher) => (
              <Column
                key={teacher.id}
                id={teacher.id}
                title={teacher.name}
                taken={otherNames(ws.teachers, teacher.id)}
                fresh={fresh === teacher.id}
                width={fixed ? "w-[28rem]" : "w-72"}
                onRename={(name) => s.updateTeacher(teacher.id, { name })}
                onDelete={() => s.removeTeacher(teacher.id)}
              >
                <SectionLabel>{t("teachers.places")}</SectionLabel>
                {teacher.placeIds.length === 0 && <p className="px-1 text-sm text-slate-500">{t("teachers.anyPlace")}</p>}
                {ws.places
                  .filter((p) => teacher.placeIds.includes(p.id))
                  .map((p) => (
                    <Chip
                      key={p.id}
                      label={p.name}
                      color={p.color}
                      to={`/lieux?focus=${p.id}`}
                      taken={otherNames(ws.places, p.id)}
                      onRename={(name) => s.updatePlace(p.id, { name })}
                      onRemove={() => s.updateTeacher(teacher.id, { placeIds: teacher.placeIds.filter((x) => x !== p.id) })}
                    />
                  ))}
                <AddPicker
                  placeholder={t("teachers.placePlaceholder")}
                  options={ws.places}
                  exclude={teacher.placeIds}
                  onPick={(id) => s.updateTeacher(teacher.id, { placeIds: [...teacher.placeIds, id] })}
                  onCreate={(name) => s.updateTeacher(teacher.id, { placeIds: [...teacher.placeIds, s.addPlace(name)] })}
                />
                {fixed && paired.length > 0 && (
                  <>
                    <SectionLabel>{t("teachers.solo")}</SectionLabel>
                    <p className="px-1 text-xs text-slate-500">{t("teachers.soloHint")}</p>
                    <Pills label={t("teachers.solo")} options={paired} value={teacher.soloSportIds ?? []} onToggle={(id) => s.toggleSolo(teacher.id, id)} />
                  </>
                )}
                {fixed && <Lessons teacher={teacher} brush={brush} />}
              </Column>
            ))}
            <AddColumn label={t("teachers.add")} onAdd={add} />
          </Board>
        </>
      )}
    </>
  );
}

function ClassBrush({ brush, onChange }: { brush: Brush; onChange: (b: Brush) => void }) {
  const t = useT();
  const { ws, addClass } = useStore();
  const [name, setName] = useState("");
  const pill = (on: boolean) =>
    clsx(
      "flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-sm font-medium transition",
      on ? "bg-indigo-600 text-on" : "bg-slate-100 text-slate-600 hover:text-slate-900",
    );
  const create = () => {
    const clean = className(name);
    if (!clean) return;
    // « 6eA » va dans le niveau « 6e » s'il existe
    const known = [...ws.levels].sort((a, b) => b.name.length - a.name.length).find((l) => clean.toLowerCase().startsWith(l.name.toLowerCase()));
    onChange({ ...brush, classIds: [addClass(clean, known?.id ?? null)] });
    setName("");
  };
  return (
    <StickyBar label={t("teachers.brush")}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold">{t("teachers.brush")}</span>
        {ws.classes.map((c) => {
          const on = brush.classIds.includes(c.id);
          return (
            <button
              key={c.id}
              aria-pressed={on}
              onClick={() => onChange({ ...brush, classIds: on ? brush.classIds.filter((x) => x !== c.id) : [...brush.classIds, c.id] })}
              className={pill(on)}
            >
              {c.name}
            </button>
          );
        })}
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && create()}
          onBlur={create}
          placeholder={t("teachers.newClass")}
          aria-label={t("teachers.newClass")}
          className="w-36 rounded-lg border border-dashed border-slate-300 bg-transparent px-2.5 py-1.5 text-sm outline-none focus:border-indigo-400"
        />
        <button aria-pressed={!brush.classIds.length} onClick={() => onChange({ ...brush, classIds: [] })} className={pill(!brush.classIds.length)}>
          <Eraser size={14} /> {t("teachers.erase")}
        </button>
        <label className="ml-auto flex items-center gap-2 text-sm text-slate-600">
          {t("teachers.week")}
          <select
            value={brush.week}
            onChange={(e) => onChange({ ...brush, week: e.target.value as LessonWeek })}
            className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-sm"
          >
            {(["all", "A", "B"] as const).map((w) => (
              <option key={w} value={w}>{t(`teachers.week.${w}`)}</option>
            ))}
          </select>
        </label>
      </div>
      <p className="mt-2 text-xs text-slate-500">{t("teachers.brushHint")}</p>
    </StickyBar>
  );
}

function Lessons({ teacher, brush }: { teacher: Teacher; brush: Brush }) {
  const t = useT();
  const { ws, updateTeacher } = useStore();
  const tt = ws.timetable;
  const names = new Map(ws.classes.map((c) => [c.id, c.name]));
  const painting = useRef<string[] | null>(null); // classes posées par le geste en cours
  useEffect(() => {
    const up = () => (painting.current = null);
    window.addEventListener("pointerup", up);
    return () => window.removeEventListener("pointerup", up);
  }, []);
  if (!tt) return <p className="px-1 text-sm text-slate-500">{t("teachers.noGrid")}</p>;

  const paint = (day: number, row: number, classIds: string[]) => {
    const cur = useStore.getState().ws.teachers.find((x) => x.id === teacher.id)!;
    updateTeacher(teacher.id, { lessons: paintLesson(tt, cur, day, row, classIds, brush.week) });
  };
  const already = (l: Lesson) => l.week === brush.week && l.classIds.join() === brush.classIds.join();

  return (
    <>
      <div className="flex items-center justify-between">
        <SectionLabel>{t("teachers.lessons")}</SectionLabel>
        <span className="text-xs text-slate-500">
          {t("teachers.summary", { count: teacher.lessons.length, total: fmtDuration(weeklyMinutes(teacher)) })}
        </span>
      </div>
      <TimetableGrid
        compact
        timetable={tt}
        cellClassName={() => "cursor-pointer hover:bg-indigo-50/60"}
        onCellPointerDown={(c) => {
          const same = lessonsAt(tt, teacher, c.day, c.row).some(already);
          painting.current = same ? [] : brush.classIds;
          paint(c.day, c.row, painting.current);
        }}
        onCellPointerEnter={(c) => painting.current && paint(c.day, c.row, painting.current)}
        renderCell={(c) => (
          <div className="flex h-full flex-col gap-0.5 p-0.5">
            {lessonsAt(tt, teacher, c.day, c.row).map((l, i) => (
              <span key={i} className="flex flex-1 items-center justify-center rounded bg-indigo-100 px-1 text-center text-xs font-semibold text-indigo-700">
                {l.classIds.map((x) => names.get(x)).join(" + ")}
                {l.week !== "all" && ` (${l.week})`}
              </span>
            ))}
          </div>
        )}
      />
    </>
  );
}

import clsx from "clsx";
import { AlertTriangle, CalendarX2, Eraser, MapPin, PaintBucket, Palette, Snowflake, Wand2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { DayTeachers } from "../components/DayTeachers";
import { Stepper } from "../components/RhythmEditor";
import { TimetableGrid } from "../components/TimetableGrid";
import { AddColumn, AddPicker, Board, Button, Chip, Column, EmptyState, IconButton, PageHeader, SectionLabel, Segmented, StickyBar } from "../components/ui";
import { capacityAt, MANY_CLASSES, mostClasses, sportLimit, withCapacityAt, withSportLimit } from "../lib/capacity";
import { closest, placeColor, SWATCHES, textOn, vividColors } from "../lib/colors";
import { periodKey, segmentKey, type Key } from "../lib/i18n";
import { applyBrush, brushCovered, BRUSH_GROUPS, PERIODS, removeBrush, SEGMENTS, segmentsName, type Brush } from "../lib/periods";
import { slotId } from "../lib/readiness";
import { otherNames } from "../lib/text";
import { TabIssues } from "../components/IssueList";
import { useT } from "../prefs";
import { freeName, useStore } from "../store";
import type { Place, Segment } from "../types";

/** Nombres de classes proposés pour peindre les cases. */
const COUNTS = [1, 2, 3, 4, 5, 6];

const brushLabel = (b: Brush): Key | null => (b === "all" ? "brush.all" : b === "erase" ? "brush.erase" : null);

export function PlacesPage() {
  const t = useT();
  const s = useStore();
  const { ws } = s;
  const nav = useNavigate();
  const [brush, setBrush] = useState<Brush>("all");
  /** ce qu'on peint dans les cases : quand le lieu est libre, ou combien de classes il prend */
  const [tool, setTool] = useState<"when" | "count">("when");
  const [count, setCount] = useState(1);
  const paint = useRef<{ placeId: string; add: boolean } | null>(null);

  useEffect(() => {
    const up = () => (paint.current = null);
    window.addEventListener("pointerup", up);
    return () => window.removeEventListener("pointerup", up);
  }, []);

  const apply = (placeId: string, id: string, add: boolean) => {
    const cur = useStore.getState().ws.places.find((p) => p.id === placeId)!;
    const now = cur.availability[id] ?? [];
    if (tool === "count") {
      // une case jamais ouverte s'ouvre toute l'année : dire « 2 classes » suppose que le lieu est libre
      const availability = now.length ? cur.availability : { ...cur.availability, [id]: [...SEGMENTS] };
      s.updatePlace(placeId, { availability, capacities: withCapacityAt(cur, id, count) });
      return;
    }
    const next = add ? applyBrush(now, brush) : removeBrush(now, brush);
    s.updatePlace(placeId, { availability: { ...cur.availability, [id]: next } });
  };

  const fillAll = (place: Place, segs: Segment[]) => {
    const availability: Record<string, Segment[]> = {};
    for (const c of ws.timetable!.cells) if (!c.closed) availability[slotId(c.day, c.row)] = segs;
    s.updatePlace(place.id, { availability });
  };

  const winter = new Set(ws.settings.winterSegments);
  /** des couleurs ternes, à remplacer d'un clic par des franches */
  const vivid = vividColors(ws.places);
  const dull = ws.places.some((p, i) => vivid[i].color !== p.color);
  const [fresh, setFresh] = useState("");
  const add = () => setFresh(s.addPlace(freeName((n) => t("places.defaultName", { n }), ws.places.map((p) => p.name))));
  /** « Déc – Mars » : du premier au dernier mois du pinceau. */
  const months = (b: Exclude<Brush, "erase">) => {
    const segs = b === "all" ? SEGMENTS : PERIODS[b];
    return `${t(segmentKey(segs[0])).split(" – ")[0]} – ${t(segmentKey(segs[segs.length - 1])).split(" – ")[1]}`;
  };

  if (!ws.timetable)
    return (
      <>
        <PageHeader step={4} title={t("places.title")} subtitle={t("places.subtitle")} />
      <TabIssues types={["place"]} />
        <EmptyState
          icon={<CalendarX2 />}
          title={t("places.needTimetable")}
          text={t("places.needTimetableText")}
          action={<Button variant="primary" onClick={() => nav("/")}>{t("places.import")}</Button>}
        />
      </>
    );

  return (
    <>
      <PageHeader
        step={4}
        title={t("places.title")}
        subtitle={t("places.subtitle")}
        actions={dull && <Button onClick={s.vividPlaces}><Palette size={16} /> {t("places.vivid")}</Button>}
      />
      <TabIssues types={["place"]} />
      {ws.places.length === 0 ? (
        <EmptyState
          icon={<MapPin />}
          title={t("places.empty")}
          text={t("places.emptyText")}
          action={<Button variant="primary" onClick={() => setFresh(s.addPlace(t("places.firstName")))}>{t("places.add")}</Button>}
        />
      ) : (
        <>
          <StickyBar className="flex flex-wrap items-center gap-3">
            <PaintBucket size={16} className="text-slate-600" />
            <div className="whitespace-nowrap">
              <Segmented
                value={tool}
                onChange={setTool}
                options={[
                  { value: "when", label: t("places.toolWhen") },
                  { value: "count", label: t("places.toolCount") },
                ]}
              />
            </div>
            {tool === "count" ? (
              <>
                <div className="flex items-center gap-1 rounded-xl bg-slate-100 p-1" role="radiogroup" aria-label={t("places.toolCount")}>
                  {COUNTS.map((n) => (
                    <button
                      key={n}
                      role="radio"
                      aria-checked={count === n}
                      onClick={() => setCount(n)}
                      className={clsx("rounded-lg px-3 py-1.5 text-sm font-medium transition", count === n ? "bg-white text-indigo-700 shadow-sm" : "text-slate-500 hover:text-slate-800")}
                    >
                      {n}
                    </button>
                  ))}
                </div>
                <p className="basis-full text-xs text-slate-500">{t("places.countHint", { count })}</p>
              </>
            ) : (
            <>
            <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={t("places.brush")}>
              {BRUSH_GROUPS.map(({ mode, brushes }, g) => (
                <div key={g} role="presentation" className="flex items-center gap-1 rounded-xl bg-slate-100 p-1">
                {mode && <span className="pl-2 text-xs text-slate-500">{t(`brush.${mode}`)}</span>}
                {brushes.map((b) => {
                const key = brushLabel(b);
                return (
                  <button
                    key={b}
                    role="radio"
                    aria-checked={brush === b}
                    onClick={() => setBrush(b)}
                    className={clsx(
                      "flex items-center gap-1 rounded-lg px-3 py-1.5 text-sm font-medium transition",
                      brush === b ? "bg-white text-indigo-700 shadow-sm" : "text-slate-500 hover:text-slate-800",
                    )}
                  >
                    {b === "erase" && <Eraser size={14} />}
                    {key ? t(key) : b}
                  </button>
                );
              })}
              </div>
              ))}
            </div>
            <p className="basis-full text-xs text-slate-500">
              {brush !== "erase" && (
                <span className="mr-2 inline-flex items-center gap-1 font-semibold text-slate-700">
                  {(brush === "all" ? SEGMENTS : PERIODS[brush]).some((seg) => winter.has(seg)) && <Snowflake size={12} className="text-sky-500" />}
                  {t(brush === "all" ? "brush.all" : periodKey(brush))} : {months(brush)}.
                </span>
              )}
              {t("places.brushHint")}
            </p>
            </>
            )}
          </StickyBar>

          <Board>
            {ws.places.map((pl) => {
              const others = ws.places.filter((o) => o.id !== pl.id);
              const most = mostClasses(pl);
              const varies = Object.keys(pl.capacities ?? {}).length > 0;
              const clash = closest(pl.color, others);
              return (
                <Column
                  key={pl.id}
                  id={pl.id}
                  title={pl.name}
                  taken={others.map((o) => o.name)}
                  fresh={fresh === pl.id}
                  accent={pl.color}
                  width="w-[26rem]"
                  onRename={(name) => s.updatePlace(pl.id, { name })}
                  onDelete={() => s.removePlace(pl.id)}
                >
                  <div className="flex items-center gap-3">
                    <label
                      className="relative h-9 w-9 shrink-0 cursor-pointer overflow-hidden rounded-full shadow ring-2 ring-white"
                      style={{ background: pl.color }}
                      title={t("places.custom")}
                    >
                      <input
                        type="color"
                        aria-label={t("places.custom")}
                        value={pl.color}
                        onChange={(e) => s.updatePlace(pl.id, { color: e.target.value })}
                        className="absolute inset-0 cursor-pointer opacity-0"
                      />
                    </label>
                    <div className="flex flex-wrap gap-1">
                      {SWATCHES.map((c) => {
                        const near = closest(c, others);
                        return (
                          <button
                            key={c}
                            aria-label={c}
                            title={near ? t("places.near", { name: near.name }) : c}
                            onClick={() => s.updatePlace(pl.id, { color: c })}
                            className={clsx(
                              "h-5 w-5 rounded-full transition hover:scale-110",
                              c === pl.color && "ring-2 ring-slate-900 ring-offset-1 ring-offset-white",
                            )}
                            style={{ background: c }}
                          />
                        );
                      })}
                      <IconButton
                        label={t("places.autoColor")}
                        className="h-5 w-5"
                        onClick={() => s.updatePlace(pl.id, { color: placeColor(pl.name, pl.id, others.map((o) => o.color)) })}
                      >
                        <Wand2 size={14} />
                      </IconButton>
                    </div>
                  </div>
                  {clash && (
                    <div className="flex flex-wrap items-center gap-2 rounded-lg bg-amber-50 px-3 py-1.5 text-xs text-amber-800">
                      <AlertTriangle size={14} className="shrink-0" />
                      <span className="h-3 w-3 shrink-0 rounded-full" style={{ background: clash.color }} />
                      <span className="min-w-0 flex-1">{t("places.similar", { name: clash.name })}</span>
                      <button
                        className="font-semibold underline"
                        onClick={() => s.updatePlace(clash.id, { color: placeColor(clash.name, clash.id, ws.places.filter((o) => o.id !== clash.id).map((o) => o.color)) })}
                      >
                        {t("places.recolor", { name: clash.name })}
                      </button>
                    </div>
                  )}
                  <div className="flex flex-wrap items-center gap-1 text-xs">
                    <span className="text-slate-400">{t("places.usedBy")}</span>
                    {ws.sports.filter((sp) => sp.placeIds.includes(pl.id)).map((sp) => (
                      <Link
                        key={sp.id}
                        to={`/sports?focus=${sp.id}`}
                        className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-600 transition hover:bg-indigo-50 hover:text-indigo-600"
                      >
                        {sp.name}
                      </Link>
                    ))}
                    {!ws.sports.some((sp) => sp.placeIds.includes(pl.id)) && <span className="italic text-slate-400">{t("places.unused")}</span>}
                  </div>
                  <div role="group" aria-label={t("places.outdoorHint")}>
                    <Segmented
                      value={pl.outdoor ? "out" : "in"}
                      onChange={(v) => s.updatePlace(pl.id, { outdoor: v === "out" })}
                      options={[
                        { value: "in", label: t("places.indoor") },
                        { value: "out", label: t("places.outdoor") },
                      ]}
                    />
                  </div>
                  {pl.outdoor && <p className="px-1 text-xs text-slate-500">{t("places.outdoorOn")}</p>}
                  <SectionLabel>{t("places.capacity")}</SectionLabel>
                  <div className="-mx-1 divide-y divide-slate-100 rounded-xl border border-slate-100">
                    <div className="flex items-center justify-between px-3 py-1">
                      <span className="text-sm text-slate-700">{t("places.usually")}</span>
                      <Stepper value={pl.capacity} min={1} max={99} label={t("places.capacityHint")} onChange={(capacity) => s.updatePlace(pl.id, { capacity })} />
                    </div>
                    {most > 1 &&
                      ws.sports.filter((sp) => sp.placeIds.includes(pl.id)).map((sp) => (
                        <div key={sp.id} className="flex items-center justify-between px-3 py-1">
                          <span className="truncate text-sm text-slate-500">{t("places.whenSport", { sport: sp.name })}</span>
                          <Stepper
                            value={sportLimit(pl, sp.id)}
                            min={1}
                            max={most}
                            label={t("places.sportHint", { sport: sp.name })}
                            onChange={(n) => s.updatePlace(pl.id, { sportCapacity: withSportLimit(pl, sp.id, n) })}
                          />
                        </div>
                      ))}
                    {most >= MANY_CLASSES && (
                      <p className="flex items-center gap-2 bg-amber-50 px-3 py-1.5 text-xs text-amber-800">
                        <AlertTriangle size={14} className="shrink-0" /> {t("places.manyClasses", { count: most })}
                      </p>
                    )}
                  </div>
                  <div className="flex items-center justify-between">
                    <SectionLabel>{t("places.availability")}</SectionLabel>
                    <div className="flex gap-1">
                      <Button size="sm" variant="ghost" onClick={() => fillAll(pl, [...SEGMENTS])}>{t("places.fill")}</Button>
                      <Button size="sm" variant="ghost" onClick={() => fillAll(pl, [])}>{t("places.clear")}</Button>
                    </div>
                  </div>
                  <p className="px-1 text-xs text-slate-500">{t("places.availabilityHint")}</p>
                  <div className="touch-none">
                    <TimetableGrid
                      compact
                      timetable={ws.timetable!}
                      cellClassName={() => "cursor-crosshair hover:brightness-95"}
                      onCellPointerDown={(_, id) => {
                        const add = tool === "count" || brush === "erase" || !brushCovered(pl.availability[id] ?? [], brush);
                        paint.current = { placeId: pl.id, add };
                        apply(pl.id, id, add);
                      }}
                      onCellPointerEnter={(_, id) => {
                        if (paint.current?.placeId === pl.id) apply(pl.id, id, paint.current.add);
                      }}
                      renderCell={(c, id) => {
                        if (c.closed) return null;
                        const segs = pl.availability[id] ?? [];
                        const full = segs.length === SEGMENTS.length;
                        const room = capacityAt(pl, id);
                        const when = full ? t("places.year") : segmentsName(segs);
                        return (
                          <div
                            className="absolute inset-0 flex items-center justify-center overflow-hidden text-[11px] font-semibold leading-none text-slate-800"
                            data-testid={`avail-${pl.id}-${id}`}
                            style={full ? { background: pl.color, color: textOn(pl.color) } : segs.length ? { background: `color-mix(in srgb, ${pl.color} 35%, transparent)` } : undefined}
                            title={segs.length ? `${segs.map((seg) => t(segmentKey(seg))).join(", ")} · ${t("places.atOnce", { count: room })}` : t("places.never")}
                          >
                            {tool === "count" && segs.length > 0 ? <span className="text-sm">{room}</span> : when}
                            {tool === "when" && varies && segs.length > 0 && <span className="ml-1 opacity-75">×{room}</span>}
                          </div>
                        );
                      }}
                    />
                  </div>
                  <SectionLabel>{t("places.teachers")}</SectionLabel>
                  {ws.teachers
                    .filter((x) => x.placeIds.includes(pl.id))
                    .map((x) => (
                      <Chip
                        key={x.id}
                        label={x.name}
                        to={`/profs?focus=${x.id}`}
                        taken={otherNames(ws.teachers, x.id)}
                        onRename={(name) => s.updateTeacher(x.id, { name })}
                        onRemove={() => s.updateTeacher(x.id, { placeIds: x.placeIds.filter((id) => id !== pl.id) })}
                      />
                    ))}
                  <p className="px-1 text-xs text-slate-500">{t("places.teachersHint")}</p>
                  <AddPicker
                    placeholder={t("places.teacherPlaceholder")}
                    options={ws.teachers}
                    exclude={ws.teachers.filter((x) => x.placeIds.includes(pl.id)).map((x) => x.id)}
                    onPick={(id) => s.updateTeacher(id, { placeIds: [...ws.teachers.find((x) => x.id === id)!.placeIds, pl.id] })}
                    onCreate={(name) => s.updateTeacher(s.addTeacher(name), { placeIds: [pl.id] })}
                  />
                  <DayTeachers value={pl.teachersByDay} hint={t("days.placeHint")} onChange={(teachersByDay) => s.updatePlace(pl.id, { teachersByDay })} />
                </Column>
              );
            })}
            <AddColumn label={t("places.add")} onAdd={add} />
          </Board>
        </>
      )}
    </>
  );
}

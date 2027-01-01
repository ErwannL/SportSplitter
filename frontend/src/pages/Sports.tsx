import { Volleyball } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { DayTeachers } from "../components/DayTeachers";
import { TabIssues } from "../components/IssueList";
import { sportLimit } from "../lib/capacity";
import { otherNames } from "../lib/text";
import { useT } from "../prefs";
import { freeName, useStore } from "../store";
import { AddColumn, AddPicker, Board, Button, Checkbox, Chip, Column, EmptyState, PageHeader, Pills, SectionLabel, Segmented } from "../components/ui";
import type { Sport } from "../types";

export function SportsPage() {
  const t = useT();
  const s = useStore();
  const { ws } = s;
  const nav = useNavigate();
  const [fresh, setFresh] = useState("");
  /** nombre de classes réunies par une barrette, et sports dont aucun lieu n'est assez grand pour ça */
  const pair = ws.settings.barretteMinGroups;
  const tooSmall = (sp: Sport) => sp.placeIds.length > 0 && ws.places.every((p) => !sp.placeIds.includes(p.id) || sportLimit(p, sp.id) < pair);
  const add = () => setFresh(s.addSport(freeName((n) => t("sports.defaultName", { n }), ws.sports.map((x) => x.name))));

  return (
    <>
      <PageHeader
        step={3}
        title={t("sports.title")}
        subtitle={t("sports.subtitle")}
      />
      <TabIssues types={["sport"]} />
      {ws.sports.length === 0 ? (
        <EmptyState
          icon={<Volleyball />}
          title={t("sports.empty")}
          text={t("sports.emptyText")}
          action={
            <div className="flex gap-2">
              <Button variant="primary" onClick={() => nav("/classes")}>{t("sports.goClasses")}</Button>
              <Button onClick={add}>{t("sports.add")}</Button>
            </div>
          }
        />
      ) : (
        <Board>
          {ws.sports.map((sp) => {
            const levels = ws.levels.filter((l) => l.sportIds.includes(sp.id));
            const known = sp.placeIds.filter((id) => ws.places.some((p) => p.id === id));
            /** échange un lieu avec celui qui le précède */
            const up = (i: number) => s.updateSport(sp.id, { placeIds: known.map((id, k) => (k === i ? known[i - 1] : k === i - 1 ? known[i] : id)) });
            return (
              <Column
                key={sp.id}
                id={sp.id}
                title={sp.name}
                taken={otherNames(ws.sports, sp.id)}
                fresh={fresh === sp.id}
                width="w-72"
                accent={sp.priority ? "#4f46e5" : "#cbd5e1"}
                onRename={(name) => s.updateSport(sp.id, { name })}
                onDelete={() => s.removeSport(sp.id)}
              >
                <div className="-mx-1 flex flex-col divide-y divide-slate-100 rounded-xl border border-slate-100">
                  <Checkbox label={t("sports.priority")} hint={t("sports.priorityHint")} checked={sp.priority} onChange={(priority) => s.updateSport(sp.id, { priority })} />
                  <Checkbox label={t("sports.barrette")} hint={t("sports.barretteHint")} checked={sp.barrette} onChange={(barrette) => s.updateSport(sp.id, { barrette })} />
                </div>
                {sp.barrette && (
                  <>
                    <div role="group" aria-label={t("sports.barretteWith")}>
                      <Segmented
                        value={sp.barretteMixed ? "mixed" : "same"}
                        onChange={(v) => s.updateSport(sp.id, { barretteMixed: v === "mixed" })}
                        options={[
                          { value: "same", label: t("sports.barretteSame") },
                          { value: "mixed", label: t("sports.barretteMixed") },
                        ]}
                      />
                    </div>
                    <p className="px-1 text-xs text-slate-500">
                      {t(ws.preferences.scheduling === "fixed" ? "sports.barretteFixed" : "sports.barretteOn", { count: pair })}
                      {tooSmall(sp) && <span role="alert" className="mt-1 block font-semibold text-amber-800">{t("sports.barretteRoom", { count: pair })}</span>}
                    </p>
                    {ws.preferences.scheduling === "fixed" && ws.teachers.length > 0 && (
                      <>
                        <SectionLabel>{t("sports.solo")}</SectionLabel>
                        <Pills
                          label={t("sports.solo")}
                          options={ws.teachers}
                          value={ws.teachers.filter((x) => x.soloSportIds?.includes(sp.id)).map((x) => x.id)}
                          onToggle={(id) => s.toggleSolo(id, sp.id)}
                        />
                      </>
                    )}
                  </>
                )}
                <SectionLabel>{t("sports.places")}</SectionLabel>
                {known.length > 1 && <p className="-mt-1 px-1 text-xs text-slate-500">{t("sports.placeOrder")}</p>}
                <div className="flex flex-col gap-2">
                  {known.map((id, i) => {
                    const pl = ws.places.find((p) => p.id === id)!;
                    return (
                      <Chip
                        key={id}
                        label={pl.name}
                        to={`/lieux?focus=${pl.id}`}
                        taken={otherNames(ws.places, pl.id)}
                        onRename={(name) => s.updatePlace(pl.id, { name })}
                        color={pl.color}
                        rank={known.length > 1 ? i + 1 : undefined}
                        onUp={i > 0 ? () => up(i) : undefined}
                        sub={
                          <span className="flex items-center gap-1 text-[10px] text-slate-500">
                            {pl.outdoor && <span className="font-semibold text-emerald-600">{t("sports.ext")}</span>}
                            {t("places.atOnce", { count: sportLimit(pl, sp.id) })}
                          </span>
                        }
                        onRemove={() => s.updateSport(sp.id, { placeIds: sp.placeIds.filter((x) => x !== id) })}
                      />
                    );
                  })}
                  <AddPicker
                    placeholder={t("sports.placePlaceholder")}
                    options={ws.places}
                    exclude={sp.placeIds}
                    onPick={(id) => s.updateSport(sp.id, { placeIds: [...sp.placeIds, id] })}
                    onCreate={(name) => {
                      const id = s.addPlace(name);
                      const cur = useStore.getState().ws.sports.find((x) => x.id === sp.id)!;
                      s.updateSport(sp.id, { placeIds: [...cur.placeIds, id] });
                    }}
                  />
                </div>
                {ws.places.some((p) => p.outdoor && sp.placeIds.includes(p.id)) && (
                  <div className="-mx-1 rounded-xl border border-slate-100">
                    <Checkbox label={t("sports.winterOk")} hint={t("sports.winterOkHint")} checked={!!sp.winterOk} onChange={(winterOk) => s.updateSport(sp.id, { winterOk })} />
                  </div>
                )}
                {ws.preferences.scheduling === "fixed" && (
                  <label className="flex flex-col gap-1.5 px-1 text-xs text-slate-500">
                    <span className="font-semibold text-slate-700">{t("sports.backup")}</span>
                    {t("sports.backupHint")}
                    <select
                      value={sp.backupId ?? ""}
                      onChange={(e) => s.updateSport(sp.id, { backupId: e.target.value || null })}
                      className="h-9 w-full cursor-pointer rounded-xl border border-slate-200 bg-white px-2 text-sm font-medium text-slate-700"
                    >
                      <option value="">{t("sports.backupAuto")}</option>
                      {ws.sports.filter((x) => x.id !== sp.id && !x.barrette).map((x) => (
                        <option key={x.id} value={x.id}>{x.name}</option>
                      ))}
                    </select>
                  </label>
                )}
                <DayTeachers value={sp.teachersByDay} hint={t("days.sportHint")} onChange={(teachersByDay) => s.updateSport(sp.id, { teachersByDay })} />
                <div className="mt-auto flex flex-wrap gap-1 pt-2">
                  {levels.length ? (
                    levels.map((l) => (
                      <Link
                        key={l.id}
                        to={`/classes?focus=${l.id}`}
                        className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-500 transition hover:bg-indigo-50 hover:text-indigo-600"
                      >
                        {l.name}
                      </Link>
                    ))
                  ) : (
                    <span className="text-xs text-slate-400">{t("sports.noClass")}</span>
                  )}
                </div>
              </Column>
            );
          })}
          <AddColumn label={t("sports.add")} onAdd={add} />
        </Board>
      )}
    </>
  );
}

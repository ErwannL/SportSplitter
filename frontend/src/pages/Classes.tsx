import { Copy, GraduationCap } from "lucide-react";
import { useState } from "react";
import type { Key } from "../lib/i18n";
import { MODE_PERIODS } from "../lib/periods";
import { activitiesPerPeriod } from "../lib/teachers";
import { otherNames } from "../lib/text";
import { TabIssues } from "../components/IssueList";
import { useT } from "../prefs";
import { RhythmEditor, Stepper } from "../components/RhythmEditor";
import { classCount, freeName, LEVEL_PRESETS, useStore } from "../store";
import { AddColumn, AddPicker, Board, Button, Checkbox, Chip, Column, EmptyState, PageHeader, SectionLabel, Segmented } from "../components/ui";
import type { Mode } from "../types";

export function ClassesPage() {
  const t = useT();
  const s = useStore();
  const { ws } = s;
  const fixed = ws.preferences.scheduling === "fixed";
  const [fresh, setFresh] = useState("");
  const add = () => setFresh(s.addLevel(freeName((n) => t("classes.defaultName", { n }), ws.levels.map((l) => l.name))));

  /** Une classe qui a des cours sort seulement du niveau ; sans cours, elle disparaît. */
  const drop = (id: string) =>
    ws.teachers.some((x) => x.lessons.some((l) => l.classIds.includes(id))) ? s.updateClass(id, { levelId: null }) : s.removeClass(id);

  return (
    <>
      <PageHeader
        step={2}
        title={t("classes.title")}
        subtitle={t(fixed ? "classes.subtitleFixed" : "classes.subtitle")}
        actions={Object.entries(LEVEL_PRESETS).map(([k, names]) => (
          <Button key={k} size="sm" onClick={() => s.addLevels(names)}>
            + {t(`preset.${k}` as Key)}
          </Button>
        ))}
      />
      <TabIssues types={["level"]} />

      {ws.levels.length === 0 ? (
        <EmptyState
          icon={<GraduationCap />}
          title={t("classes.empty")}
          text={t("classes.emptyText")}
          action={<Button variant="primary" onClick={add}>{t("classes.add")}</Button>}
        />
      ) : (
        <Board>
          {ws.levels.map((lv) => {
            const periods = MODE_PERIODS[lv.mode].length * activitiesPerPeriod(ws, lv);
            const members = ws.classes.filter((c) => c.levelId === lv.id);
            return (
              <Column
                key={lv.id}
                width="w-80"
                id={lv.id}
                title={lv.name}
                taken={otherNames(ws.levels, lv.id)}
                fresh={fresh === lv.id}
                onRename={(name) => s.updateLevel(lv.id, { name })}
                onDelete={() => s.removeLevel(lv.id)}
              >
                <Segmented<Mode>
                  value={lv.mode}
                  onChange={(mode) => s.updateLevel(lv.id, { mode })}
                  options={[
                    { value: "trimestre", label: t("mode.trimestre") },
                    { value: "semestre", label: t("mode.semestre") },
                    { value: "cycles", label: t("mode.cycles") },
                  ]}
                />
                <Checkbox
                  checked={lv.perSession}
                  onChange={(perSession) => s.updateLevel(lv.id, { perSession })}
                  label={t("classes.perSession")}
                  hint={t("classes.perSessionHint")}
                />
                <p className="px-3 text-xs text-slate-500">{t("classes.perYear", { count: periods })}</p>
                {fixed ? (
                  <>
                    <SectionLabel>{t("classes.members")} ({members.length})</SectionLabel>
                    {members.map((c) => (
                      <Chip
                        key={c.id}
                        label={c.name}
                        taken={otherNames(ws.classes, c.id)}
                        onRename={(name) => s.updateClass(c.id, { name })}
                        onRemove={() => drop(c.id)}
                      />
                    ))}
                    <AddPicker
                      placeholder={t("classes.memberPlaceholder")}
                      options={ws.classes}
                      exclude={members.map((c) => c.id)}
                      onPick={(id) => s.updateClass(id, { levelId: lv.id })}
                      onCreate={(name) => s.addClass(name, lv.id)}
                    />
                  </>
                ) : (
                  <>
                    <SectionLabel>{t("classes.rhythm")}</SectionLabel>
                    <RhythmEditor cycle={lv.cycle} onChange={(cycle) => s.updateLevel(lv.id, { cycle })} />
                    <div className="divide-y divide-slate-100 rounded-xl border border-slate-100">
                      <div className="flex items-center justify-between px-3 py-1" title={t("classes.totalHint")}>
                        <span className="text-sm text-slate-700">{t("classes.total")}</span>
                        <Stepper value={classCount(ws, lv)} min={1} max={40} label={t("classes.totalHint")} onChange={(n) => s.setClassCount(lv.id, n)} />
                      </div>
                      {members.length > 0 && (
                        <div className="flex flex-wrap gap-1 px-3 py-2">
                          {members.map((c) => (
                            <input
                              key={c.id}
                              aria-label={t("classes.className", { name: c.name })}
                              defaultValue={c.name}
                              onBlur={(e) => {
                                const name = e.target.value.trim();
                                if (name) s.updateClass(c.id, { name });
                                else e.target.value = c.name;
                              }}
                              className="w-14 rounded-lg border border-slate-200 bg-transparent px-1 py-0.5 text-center text-xs font-medium text-slate-700 focus:border-indigo-400"
                            />
                          ))}
                        </div>
                      )}
                    </div>
                    <p className="px-3 text-xs text-slate-500">{t("classes.totalText")}</p>
                  </>
                )}
                <div className="flex items-center justify-between">
                  <SectionLabel>{t("classes.sports")}</SectionLabel>
                  <span className="text-xs text-slate-400">
                    {t("classes.count", { count: lv.sportIds.length, periods })}
                  </span>
                </div>
                <div className="flex flex-col gap-2">
                  {lv.sportIds.map((id) => {
                    const sp = ws.sports.find((x) => x.id === id);
                    if (!sp) return null;
                    return (
                      <Chip
                        key={id}
                        label={sp.name}
                        to={`/sports?focus=${sp.id}`}
                        taken={otherNames(ws.sports, id)}
                        onRename={(name) => s.updateSport(id, { name })}
                        sub={sp.priority ? <span className="rounded bg-indigo-100 px-1.5 text-[10px] font-semibold text-indigo-700">{t("sports.prio")}</span> : undefined}
                        onRemove={() => s.updateLevel(lv.id, { sportIds: lv.sportIds.filter((x) => x !== id) })}
                      />
                    );
                  })}
                  <AddPicker
                    placeholder={t("classes.sportPlaceholder")}
                    options={ws.sports}
                    exclude={lv.sportIds}
                    onPick={(id) => s.updateLevel(lv.id, { sportIds: [...lv.sportIds, id] })}
                    onCreate={(name) => {
                      const id = s.addSport(name);
                      const cur = useStore.getState().ws.levels.find((l) => l.id === lv.id)!;
                      s.updateLevel(lv.id, { sportIds: [...cur.sportIds, id] });
                    }}
                  />
                </div>
                {ws.levels.some((l) => lv.sportIds.some((id) => !l.sportIds.includes(id))) && (
                  <Button size="sm" variant="ghost" onClick={() => s.shareSports(lv.id)}>
                    <Copy size={14} /> {t("classes.shareSports")}
                  </Button>
                )}
                {lv.sportIds.length > 0 && lv.sportIds.length < periods && (
                  <p className="px-1 text-xs text-slate-400">{t("classes.fewer")}</p>
                )}
              </Column>
            );
          })}
          <AddColumn label={t("classes.add")} onAdd={add} />
        </Board>
      )}
    </>
  );
}

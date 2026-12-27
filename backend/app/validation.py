"""Vérifie qu'une configuration est complète avant de lancer le solveur."""

from __future__ import annotations

from collections import Counter

from .grid import fmt_time, lesson_rows
from .messages import issue
from .schemas import Issue, Workspace

MANY_CLASSES = 10  # au-delà, c'est sans doute un nombre d'élèves
LONG_SESSION = 240  # minutes d'affilée


def norm(name: str) -> str:
    return " ".join(name.strip().lower().split())


def validate(ws: Workspace) -> list[Issue]:
    if ws.timetable is None:
        return [issue("no_timetable", target_type="timetable")]

    issues: list[Issue] = []
    for row in ws.timetable.rows:
        if row.minutes <= 0:
            issues.append(issue("row_no_duration", target_type="timetable", row=row.label))

    sports = {s.id: s for s in ws.sports}
    places = {p.id: p for p in ws.places}
    fixed = ws.preferences.scheduling == "fixed"
    used_sports: set[str] = set()
    if fixed:
        issues += _teachers(ws)
    # avec les emplois du temps des professeurs, seuls les niveaux qui ont une classe comptent
    taught = {c.level_id for c in ws.classes}
    if not ws.levels:
        issues.append(issue("no_level", target_type="level"))
    for lv in ws.levels:
        if fixed and lv.id not in taught:
            continue
        if not fixed and not any(lv.cycle):
            issues.append(issue("level_no_session", target=lv.id, target_type="level", level=lv.name))
        longest = max((m for week in lv.cycle for m in week), default=0)
        if not fixed and longest >= LONG_SESSION:
            issues.append(issue("session_long", severity="warning", target=lv.id, target_type="level", level=lv.name,
                                duration=fmt_time(longest), half=fmt_time(longest // 2)))
        valid = [sid for sid in lv.sport_ids if sid in sports]
        if not valid:
            issues.append(issue("level_no_sport", target=lv.id, target_type="level", level=lv.name))
        used_sports.update(valid)

    for sid in sorted(used_sports):
        sp = sports[sid]
        if not [pid for pid in sp.place_ids if pid in places]:
            issues.append(issue("sport_no_place", target=sid, target_type="sport", sport=sp.name))

    for pl in ws.places:
        if not any(pl.availability.values()):
            issues.append(issue("place_never_available", severity="warning", target=pl.id, target_type="place",
                                place=pl.name))
        most = max([pl.capacity, *pl.capacities.values()])
        if most >= MANY_CLASSES:
            issues.append(issue("capacity_high", severity="warning", target=pl.id, target_type="place",
                                place=pl.name, count=most))

    seen: set[str] = set()
    for lv in ws.levels:
        key = norm(lv.name)
        if key in seen:
            issues.append(issue("duplicate_level", target=lv.id, target_type="level", level=lv.name))
        seen.add(key)
    twice = [n for n, k in Counter(c.name.strip() for c in ws.classes).items() if k > 1]
    if twice:
        issues.append(issue("duplicate_class", severity="warning", target_type="level", classes=", ".join(twice)))
    return issues


def _teachers(ws: Workspace) -> list[Issue]:
    issues: list[Issue] = []
    levels = {lv.id for lv in ws.levels}
    names = {c.id: c.name for c in ws.classes}
    if not any(t.lessons for t in ws.teachers):
        return [issue("no_teacher_lesson", target_type="teacher")]
    present: dict[tuple, list[str]] = {}
    for t in ws.teachers:
        if not t.lessons:
            issues.append(issue("teacher_no_lesson", severity="warning", target=t.id, target_type="teacher",
                                teacher=t.name))
        for le in t.lessons:
            if lesson_rows(ws.timetable, le) is None:
                issues.append(issue("lesson_off_grid", target=t.id, target_type="teacher", teacher=t.name,
                                    day=le.day, time=fmt_time(le.start)))
            for cid in le.class_ids:
                present.setdefault((cid, le.day, le.start, le.week), []).append(t.name)
    used = {cid for cid, *_ in present}
    for c in ws.classes:
        if c.id in used and c.level_id not in levels:
            issues.append(issue("class_no_level", target_type="teacher", level=c.name))
    idle = [c.name for c in ws.classes if c.id not in used and c.level_id in levels]
    if idle:
        issues.append(issue("class_no_lesson", severity="warning", target_type="teacher", classes=", ".join(idle)))
    for (cid, day, start, _), who in present.items():
        if len(who) > 1 and cid in names:
            issues.append(issue("teacher_overlap", severity="warning", target_type="teacher", level=names[cid],
                                teachers=", ".join(who), day=day, time=fmt_time(start)))
    return issues


def blocking(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.severity == "error"]

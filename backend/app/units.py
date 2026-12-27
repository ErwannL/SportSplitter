"""Classes réelles d'un niveau (6eA, 6eB…) quand SportSplitter place lui-même les séances.

Un niveau de 10 classes dont 2 ont EPS en même temps devient 5 « unités » de 2 classes. Chaque unité est planifiée
comme un petit niveau, puis le résultat est réécrit classe par classe. Un niveau sans classes nommées reste tel quel.
"""

from __future__ import annotations

from .messages import render
from .schemas import Issue, SchoolClass, Solution, Workspace

Units = dict[str, tuple[str, list[SchoolClass]]]  # unité -> (niveau, classes)


def split(ws: Workspace) -> tuple[Workspace, Units]:
    units: Units = {}
    levels = []
    for lv in ws.levels:
        members = [c for c in ws.classes if c.level_id == lv.id]
        if not members:
            levels.append(lv)
        for i in range(0, len(members), lv.groups):
            group = members[i:i + lv.groups]
            uid = f"{lv.id}/{i // lv.groups}"
            units[uid] = (lv.id, group)
            levels.append(lv.model_copy(update={"id": uid, "groups": len(group)}))
    return ws.model_copy(update={"levels": levels}), units


def join_issues(units: Units, issues: list[Issue]) -> list[Issue]:
    """Problèmes rapportés au niveau, sans répétition."""
    for i in issues:
        if i.target in units:
            i.target = units[i.target][0]
    return list({(i.code, i.target, i.message): i for i in issues}.values())


def join(units: Units, solutions: list[Solution]) -> None:
    """Réécrit les solutions (sur place) : une affectation par classe au lieu d'une par unité."""
    for sol in solutions:
        habits: dict[str, str] = {}  # classe -> son professeur, gardé autant que possible
        out = []
        for a in sol.assignments:
            if a.level_id not in units:
                out.append(a)
                continue
            level_id, members = units[a.level_id]
            seats = [(p, p.teacher_ids[k] if k < len(p.teacher_ids) else None)
                     for p in a.placements for k in range(p.groups)]
            waiting = []
            chosen = {}
            for c in members:
                seat = next((s for s in seats if s[1] and s[1] == habits.get(c.id)), None)
                if seat:
                    seats.remove(seat)
                    chosen[c.id] = seat
                else:
                    waiting.append(c)
            chosen.update({c.id: seat for c, seat in zip(waiting, seats, strict=True)})
            for c in members:
                place, tid = chosen[c.id]
                if tid:
                    habits.setdefault(c.id, tid)
                one = place.model_copy(update={"groups": 1, "teacher_ids": [tid] if tid else []})
                out.append(a.model_copy(update={"level_id": level_id, "class_id": c.id, "placements": [one]}))
        sol.assignments = out
        sol.plan = {key: plan for uid, plan in sol.plan.items()
                    for key in ([c.id for c in units[uid][1]] if uid in units else [uid])}
        for v in sol.violations:
            if v.level_id in units:
                level_id, members = units[v.level_id]
                v.level_id = level_id
                v.params = {**v.params, "level": " + ".join(c.name for c in members)}
                v.message = render(v.rule, v.params)

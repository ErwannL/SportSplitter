"""Classes réelles d'un niveau (6eA, 6eB…) quand SportSplitter place lui-même les séances.

Chaque classe est planifiée comme un petit niveau (une « unité »), puis le résultat est réécrit classe par classe. Un
niveau sans classes nommées compte pour une seule classe.
"""

from __future__ import annotations

from .messages import render
from .schemas import Issue, SchoolClass, Solution, Workspace

Units = dict[str, tuple[str, SchoolClass]]  # unité -> (niveau, classe)


def split(ws: Workspace) -> tuple[Workspace, Units]:
    units: Units = {}
    levels = []
    for lv in ws.levels:
        members = [c for c in ws.classes if c.level_id == lv.id]
        if not members:
            levels.append(lv)
        for c in members:
            uid = f"{lv.id}/{c.id}"
            units[uid] = (lv.id, c)
            levels.append(lv.model_copy(update={"id": uid}))
    return ws.model_copy(update={"levels": levels}), units


def join_issues(units: Units, issues: list[Issue]) -> list[Issue]:
    """Problèmes rapportés au niveau, sans répétition."""
    for i in issues:
        if i.target in units:
            i.target = units[i.target][0]
    return list({(i.code, i.target, i.message): i for i in issues}.values())


def join(units: Units, solutions: list[Solution]) -> None:
    """Réécrit les solutions (sur place) : les unités redeviennent des classes."""
    for sol in solutions:
        for a in sol.assignments:
            if a.level_id in units:
                a.level_id, cls = units[a.level_id]
                a.class_id = cls.id
        sol.plan = {units[uid][1].id if uid in units else uid: plan for uid, plan in sol.plan.items()}
        for v in sol.violations:
            if v.level_id in units:
                v.level_id, cls = units[v.level_id]
                v.params = {**v.params, "level": cls.name}
                v.message = render(v.rule, v.params)

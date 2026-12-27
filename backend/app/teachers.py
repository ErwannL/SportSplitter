"""Professeurs : qui encadre quelle classe quand SportSplitter place lui-même les séances.

(Avec les emplois du temps des professeurs, voir ``fixed.py`` : le professeur de chaque cours est déjà connu.)
"""

from __future__ import annotations

from math import lcm

from ortools.sat.python import cp_model

from .messages import render
from .schemas import PERIODS, Solution, Teacher, Violation, Workspace


def allowed_teachers(ws: Workspace, place_id: str) -> list[Teacher]:
    """Professeurs qui peuvent être dans ce lieu (aucun lieu attribué = partout)."""
    return [t for t in ws.teachers if not t.place_ids or place_id in t.place_ids]


def assign_all(ws: Workspace, solutions: list[Solution]) -> None:
    """Affecte un professeur à chaque classe de chaque solution (sur place)."""
    if not ws.teachers:
        return
    known: dict[tuple, dict] = {}  # beaucoup de solutions ne diffèrent que par le sport
    for sol in solutions:
        key = tuple((a.level_id, a.week, a.day, a.row, a.span, a.period, p.place_id, p.groups)
                    for a in sol.assignments for p in a.placements)
        if key not in known:
            known[key] = _assign(ws, sol)
        _apply(ws, sol, known[key])


def _assign(ws: Workspace, sol: Solution) -> dict[tuple[int, int], list[str]]:
    """(affectation, placement) -> professeurs. Un professeur n'est jamais à deux endroits à la fois ; chaque niveau
    garde le moins de professeurs différents possible, et les heures sont réparties."""
    m = cp_model.CpModel()
    cycles = {lv.id: len(lv.cycle) for lv in ws.levels}
    weeks = lcm(*cycles.values())
    take: dict[tuple[int, int, str], cp_model.IntVar] = {}
    busy: dict[tuple, list] = {}
    follows: dict[tuple[str, str], cp_model.IntVar] = {}
    hours: dict[str, list] = {t.id: [] for t in ws.teachers}
    missing = []
    for ai, a in enumerate(sol.assignments):
        for pi, pl in enumerate(a.placements):
            chosen = []
            for t in allowed_teachers(ws, pl.place_id):
                v = take[ai, pi, t.id] = m.new_bool_var("")
                chosen.append(v)
                pair = follows.setdefault((a.level_id, t.id), m.new_bool_var(""))
                m.add_implication(v, pair)
                hours[t.id].append(a.minutes * len(PERIODS[a.period]) * v)
                for real in range(a.week, weeks, cycles[a.level_id]):
                    for r in range(a.row, a.row + a.span):
                        for seg in PERIODS[a.period]:
                            busy.setdefault((t.id, real, a.day, r, seg), []).append(v)
            gap = m.new_int_var(0, pl.groups, "")
            m.add(sum(chosen) + gap == pl.groups)
            missing.append(gap)
    for terms in busy.values():
        m.add_at_most_one(terms)
    top = m.new_int_var(0, 10**7, "")  # professeur le plus chargé
    for terms in hours.values():
        m.add(sum(terms) <= top)
    m.minimize(10**9 * sum(missing) + 10**7 * sum(follows.values()) + top)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 1.0
    solver.solve(m)
    out: dict[tuple[int, int], list[str]] = {}
    for (ai, pi, tid), v in take.items():
        if solver.value(v):
            out.setdefault((ai, pi), []).append(tid)
    return out


def _apply(ws: Workspace, sol: Solution, chosen: dict[tuple[int, int], list[str]]) -> None:
    levels = {lv.id: lv.name for lv in ws.levels}
    places = {p.id: p.name for p in ws.places}
    for ai, a in enumerate(sol.assignments):
        for pi, pl in enumerate(a.placements):
            pl.teacher_ids = list(chosen.get((ai, pi), []))
            if len(pl.teacher_ids) < pl.groups:
                params = {"level": levels[a.level_id], "place": places[pl.place_id], "period": a.period}
                sol.violations.append(Violation(rule="no_teacher", levelId=a.level_id, period=a.period,
                                                placeId=pl.place_id, params=params,
                                                message=render("no_teacher", params)))

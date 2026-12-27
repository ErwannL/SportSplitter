"""Professeurs : qui encadre quelle classe quand SportSplitter place lui-même les séances.

(Avec les emplois du temps des professeurs, voir ``fixed.py`` : le professeur de chaque cours est déjà connu.)
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from math import lcm

from ortools.sat.python import cp_model

from .grid import day_key
from .messages import render
from .schemas import PERIODS, Place, Solution, Sport, Violation, Workspace


def designated(ws: Workspace, by_day: dict[str, list[str]], day: int) -> set[str]:
    """Professeurs choisis pour ce jour (vide = aucun choix)."""
    wanted = day_key(ws.timetable.days[day])  # type: ignore[union-attr]
    known = {t.id for t in ws.teachers}
    return {tid for name, ids in by_day.items() if day_key(name) == wanted for tid in ids if tid in known}


def allowed_teachers(ws: Workspace, sport: Sport, place: Place, day: int) -> frozenset[str]:
    """Professeurs qui peuvent faire ce sport dans ce lieu ce jour-là. Un professeur choisi pour le jour passe avant
    les lieux attribués ; sans lieu attribué, un professeur peut aller partout."""
    named = [ids for ids in (designated(ws, x.teachers_by_day, day) for x in (sport, place)) if ids]
    if named:
        return frozenset(set.intersection(*named))
    return frozenset(t.id for t in ws.teachers if not t.place_ids or place.id in t.place_ids)


def can_teach(ws: Workspace, who: Iterable[str], place_ids: list[str], sport: Sport, place: Place, day: int) -> bool:
    """Avec un cours déjà attribué : ``who`` = les professeurs présents, ``place_ids`` = les lieux du professeur."""
    named = [ids for ids in (designated(ws, x.teachers_by_day, day) for x in (sport, place)) if ids]
    if named:
        return all(ids & set(who) for ids in named)
    return not place_ids or place.id in place_ids


def assign_all(ws: Workspace, solutions: list[Solution], budget: float = 30.0) -> None:
    """Affecte un professeur à chaque classe de chaque solution (sur place), en ``budget`` secondes environ."""
    if not ws.teachers:
        return
    deadline = time.monotonic() + budget
    for i, sol in enumerate(solutions):
        share = (deadline - time.monotonic()) / (len(solutions) - i)
        _apply(ws, sol, _assign(ws, sol, max(0.2, min(1.0, share))))


def _assign(ws: Workspace, sol: Solution, limit: float) -> dict[tuple[int, int], list[str]]:
    """(affectation, placement) -> professeurs. Un professeur n'est jamais à deux endroits à la fois ; chaque niveau
    garde le moins de professeurs différents possible, et les heures sont réparties."""
    m = cp_model.CpModel()
    cycles = {lv.id: len(lv.cycle) for lv in ws.levels}
    sports = {s.id: s for s in ws.sports}
    places = {p.id: p for p in ws.places}
    weeks = lcm(*cycles.values())
    take: dict[tuple[int, int, str], cp_model.IntVar] = {}
    busy: dict[tuple, list] = {}
    when: dict[tuple[int, int, str], list[tuple]] = {}
    follows: dict[tuple[str, str], cp_model.IntVar] = {}
    hours: dict[str, list] = {t.id: [] for t in ws.teachers}
    missing = []
    for ai, a in enumerate(sol.assignments):
        for pi, pl in enumerate(a.placements):
            chosen = []
            for tid in sorted(allowed_teachers(ws, sports[a.sport_id], places[pl.place_id], a.day)):
                v = take[ai, pi, tid] = m.new_bool_var("")
                chosen.append(v)
                pair = follows.setdefault((a.level_id, tid), m.new_bool_var(""))
                m.add_implication(v, pair)
                hours[tid].append(a.minutes * len(PERIODS[a.period]) * v)
                when[ai, pi, tid] = [(tid, real, a.day, r, seg) for real in range(a.week, weeks, cycles[a.level_id])
                                     for r in range(a.row, a.row + a.span) for seg in PERIODS[a.period]]
                for key in when[ai, pi, tid]:
                    busy.setdefault(key, []).append(v)
            gap = m.new_int_var(0, pl.groups, "")
            m.add(sum(chosen) + gap == pl.groups)
            missing.append(gap)
    for terms in busy.values():
        m.add_at_most_one(terms)
    top = m.new_int_var(0, 10**7, "")  # professeur le plus chargé
    for terms in hours.values():
        m.add(sum(terms) <= top)
    m.minimize(10**9 * sum(missing) + 10**7 * sum(follows.values()) + top)
    first = _first_try(sol, when)
    for key, v in take.items():
        m.add_hint(v, key in first)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = limit
    if solver.solve(m) in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        first = {key for key, v in take.items() if solver.value(v)}
    out: dict[tuple[int, int], list[str]] = {}
    for ai, pi, tid in sorted(first):
        out.setdefault((ai, pi), []).append(tid)
    return out


def _first_try(sol: Solution, when: dict[tuple[int, int, str], list[tuple]]) -> set[tuple[int, int, str]]:
    """Affectation simple, point de départ du calcul : d'abord les cours qui ont le moins de professeurs possibles,
    puis un professeur que le niveau connaît déjà."""
    options: dict[tuple[int, int], list[str]] = {}
    for ai, pi, tid in when:
        options.setdefault((ai, pi), []).append(tid)
    taken: set[tuple] = set()
    known: set[tuple[str, str]] = set()
    chosen: set[tuple[int, int, str]] = set()
    for (ai, pi), who in sorted(options.items(), key=lambda kv: (len(kv[1]), sol.assignments[kv[0][0]].day, kv[0])):
        level = sol.assignments[ai].level_id
        free = [tid for tid in who if taken.isdisjoint(when[ai, pi, tid])]
        free.sort(key=lambda tid: (level, tid) not in known)
        for tid in free[:sol.assignments[ai].placements[pi].groups]:
            chosen.add((ai, pi, tid))
            known.add((level, tid))
            taken.update(when[ai, pi, tid])
    return chosen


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

"""Établissements tirés au hasard : chaque planning rendu est revérifié règle par règle, sans réutiliser le solveur."""

from __future__ import annotations

import random
from collections import Counter, defaultdict

import pytest

from app.fixed import _Fixed
from app.schemas import PERIODS, Lesson, Solution, Teacher, Workspace
from app.solver import solve

from .factories import ALL, classes, grid, level, place, slots, sport, workspace

JOURS = ["Lundi", "Mardi", "Mercredi"]


def draw(r: random.Random) -> Workspace:
    days, rows = r.choice([2, 3]), r.choice([3, 4])
    tt = grid(days, [60] * rows, closed={(0, 1)} if r.random() < 0.3 else ())
    tt.days = JOURS[:days]
    open_slots, sids = slots(tt), [f"s{k}" for k in range(5)]
    places = [place(f"p{i}",
                    {x: r.choice([ALL] * 4 + [["Q1"], ["Q2", "Q3"], ["Q1", "Q2"]]) for x in open_slots if r.random() < 0.9},
                    outdoor=r.random() < 0.3, capacity=r.choice([1, 1, 2, 3]),
                    capacities={x: r.choice([1, 2, 3]) for x in open_slots if r.random() < 0.2},
                    sportCapacity={s: r.choice([1, 2]) for s in sids if r.random() < 0.25})
              for i in range(r.choice([1, 2, 3]))]
    pids = [p.id for p in places]
    sports = [sport(s, r.sample(pids, r.randint(1, len(pids))), priority=r.random() < 0.15, barrette=r.random() < 0.3,
                    mixed=r.random() < 0.5)
              for s in sids]
    levels = [level(name, r.sample(sids, r.randint(1, 5)), mode=r.choice(["trimestre", "semestre", "cycles"]),
                    cycle=r.choice([[[60]], [[120]], [[60, 60]], [[60], [120]], [[60], []]]))
              for name in ["6e", "5e"][:r.choice([1, 2])]]
    ws = workspace(tt, levels, sports, places, maxSolutions=3, timeLimit=2, winterRule=r.choice(["soft", "hard", "off"]),
                   allowRepeat=r.random() < 0.8, priorityRequired=r.random() < 0.7, sameDayAllowed=r.random() < 0.4)
    for lv in levels:
        lv.per_session = r.random() < 0.3
        classes(ws, lv.id, r.choice([0, 1, 2, 3, 4]))
    ws.teachers = [Teacher(id=f"t{i}", name=f"T{i}", placeIds=r.sample(pids, 1) if r.random() < 0.2 else [])
                   for i in range(r.choice([0, 2, 3, 4]))]
    if ws.teachers and r.random() < 0.4:
        ws.sports[0].teachers_by_day = {"Lundi": ["t0"]}
    if ws.teachers and ws.classes and r.random() < 0.5:
        ws.preferences.scheduling = "fixed"
        taken: set = set()
        for c in ws.classes:
            t, day, hour = r.choice(ws.teachers), r.choice(tt.days), 8 + r.randrange(rows)
            if (t.id, day, hour) not in taken:
                taken.add((t.id, day, hour))
                t.lessons.append(Lesson(day=day, start=hour * 60, end=hour * 60 + 60, classIds=[c.id],
                                        week=r.choice(["all", "A", "B"])))
    return ws


def broken_rules(ws: Workspace, sol: Solution) -> set[str]:
    out: set[str] = set()
    places, sports = {p.id: p for p in ws.places}, {s.id: s for s in ws.sports}
    levels, teachers = {lv.id: lv for lv in ws.levels}, {t.id: t for t in ws.teachers}
    slot_of = {(c.day, c.row): c.slot_id for c in ws.timetable.cells if not c.closed}  # type: ignore[union-attr]
    fixed = ws.preferences.scheduling == "fixed"
    weeks = sol.weeks if fixed else 2
    full: dict[tuple, float] = defaultdict(float)
    busy: Counter = Counter()
    pairs: dict[tuple, set[str]] = defaultdict(set)
    for a in sol.assignments:
        (spot,), sp, who = a.placements, sports[a.sport_id], a.class_id or a.level_id
        pl, segs = places[spot.place_id], PERIODS[a.period]
        day = ws.timetable.days[a.day]  # type: ignore[union-attr]
        chosen = [x.teachers_by_day[day] for x in (sp, pl) if x.teachers_by_day.get(day)]
        for t in spot.teacher_ids:
            if not chosen and teachers[t].place_ids and pl.id not in teachers[t].place_ids:
                out.add("prof hors de ses lieux")
            if any(t not in some for some in chosen):
                out.add("pas le prof du jour")
        if sp.id not in levels[a.level_id].sport_ids or pl.id not in sp.place_ids:
            out.add("sport ou lieu non prévu")
        if pl.outdoor and ws.settings.winter_rule == "hard" and set(segs) & set(ws.settings.winter_segments):
            out.add("dehors en hiver")
        for r in range(a.row, a.row + a.span):
            slot = slot_of.get((a.day, r), "fermé")
            if not set(segs) <= set(pl.availability.get(slot, [])):
                out.add("lieu fermé")
            limit = min(pl.capacities.get(slot, pl.capacity), pl.sport_capacity.get(sp.id, 99))
            for w in range(a.week, weeks, weeks if fixed else len(levels[a.level_id].cycle)):
                for q in segs:
                    pairs["" if sp.barrette_mixed else a.level_id, sp.id, pl.id, w, a.day, r, q].add(who)
                    full[pl.id, a.day, r, q, w] += 1 / limit
                    busy.update([(x, a.day, r, q, w) for x in (who, *spot.teacher_ids)])
    if max(full.values()) > 1.0001:
        out.add("lieu trop plein")
    if max(busy.values()) > 1:
        out.add("classe ou prof à deux endroits")
    # horaires fixés : une classe qui n'a pas de partenaire à toutes ses heures a le droit d'y aller seule
    due = _Fixed(ws).paired if fixed else {s.id: {*sol.plan} for s in ws.sports if s.barrette}
    if any(v & due.get(k[1], set()) and len(v) < ws.settings.barrette_min_groups for k, v in pairs.items()):
        out.add("barrette seule")
    level_of = {c.id: c.level_id for c in ws.classes}
    for who, plan in sol.plan.items():
        done = [s for sids in plan.values() for s in sids]
        must = [s for s in levels[level_of.get(who, who)].sport_ids if sports[s].priority and not sports[s].barrette]  # type: ignore[index]
        if not fixed and ws.settings.priority_required and not set(must) <= set(done):
            out.add("sport obligatoire absent")
        # un ordre différent à l'un des cours reste permis : à chaque cours, les sports de l'année sont tous différents
        swapped = any(v.rule == "other_order" for v in sol.violations)
        each = {a.session: {b.period: b.sport_id for b in sol.assignments if (b.class_id, b.session) == (who, a.session)}
                for a in sol.assignments if a.class_id == who}
        lists = [list(x.values()) for x in each.values()] if swapped and not levels[level_of[who]].per_session else [done]
        if not ws.settings.allow_repeat and any(len(set(x)) < len(x) for x in lists):
            out.add("sport répété")
    return out


@pytest.mark.parametrize("seed", range(60))
def test_every_plan_respects_the_rules(seed: int):
    ws = draw(random.Random(seed))
    res = solve(ws)
    if res.status == "infeasible":
        assert any(i.severity == "error" for i in res.issues)  # jamais « impossible » sans dire pourquoi
    for sol in res.solutions:
        assert broken_rules(ws, sol) == set()
        assert (res.status == "ok") == all(v.rule == "no_teacher" for v in sol.violations)

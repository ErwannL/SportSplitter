"""Répartition des sports et des lieux quand les horaires sont déjà fixés.

Chaque professeur a son emploi du temps avec ses classes dedans : on ne déplace aucun cours. Il reste à choisir,
pour toutes les classes à la fois, le sport de chaque période et le lieu de chaque cours. Le résultat dit donc quel
professeur est où, avec quelle classe et pour quel sport.

* ``x[c, p, k, s]`` : la classe ``c`` fait le sport ``s`` pendant la période ``p`` (à son cours ``k`` si le niveau a
  une activité différente par séance, sinon ``k`` = 0 et le sport est le même à tous les cours).
* ``z[q, p, s, l]`` : le cours ``q`` a lieu dans ``l`` pour le sport ``s`` pendant la période ``p``.
* ``miss[q, p]`` : aucun lieu libre. Jamais accepté dans un planning, mais permet de dire exactement quel cours bloque.
"""

from __future__ import annotations

import random
import time
from collections import Counter
from dataclasses import dataclass

from ortools.sat.python import cp_model

from .grid import lesson_rows
from .messages import issue, render
from .schemas import (
    MODE_PERIODS,
    PERIODS,
    SEGMENTS,
    Assignment,
    Issue,
    Lesson,
    Level,
    Place,
    Placement,
    SchoolClass,
    Solution,
    SolveResult,
    Teacher,
    Violation,
    Workspace,
)
from .teachers import can_teach

MAX_VARIANTS = 30  # au-delà, les variantes n'apportent plus rien à l'utilisateur
WEEKS = {"all": (0, 1), "A": (0,), "B": (1,)}


@dataclass
class Course:
    """Un cours d'une classe avec son professeur."""

    cls: SchoolClass
    level: Level
    teacher: Teacher
    lesson: Lesson
    k: int  # rang du cours dans la semaine de la classe
    day: int
    row: int
    span: int
    slots: list[str]  # cellules de la grille, pour les disponibilités des lieux

    @property
    def rows(self) -> range:
        return range(self.row, self.row + self.span)

    @property
    def act(self) -> int:
        return self.k if self.level.per_session else 0

    @property
    def weeks(self) -> tuple[int, ...]:
        return WEEKS[self.lesson.week]

    def meets(self, other: Course) -> bool:
        return (self.day == other.day and bool(set(self.rows) & set(other.rows))
                and bool(set(self.weeks) & set(other.weeks)))


def courses(ws: Workspace) -> list[Course]:
    levels = {lv.id: lv for lv in ws.levels}
    classes = {c.id: c for c in ws.classes}
    raw = []
    for t in ws.teachers:
        for le in t.lessons:
            where = lesson_rows(ws.timetable, le)
            for cid in dict.fromkeys(le.class_ids):
                if where and cid in classes and classes[cid].level_id in levels:
                    raw.append((classes[cid], t, le, where))
    # deux professeurs avec la même classe à la même heure (co-intervention) : un seul et même rang de cours
    ranks: dict[str, list] = {}
    for c, _, le, (day, row, _, _) in raw:
        ranks.setdefault(c.id, []).append((day, row, le.week))
    order = {cid: sorted(set(keys)) for cid, keys in ranks.items()}
    return [Course(c, levels[c.level_id], t, le, order[c.id].index((day, row, le.week)), day, row, span, slots)
            for c, t, le, (day, row, span, slots) in raw]


class _Fixed:
    def __init__(self, ws: Workspace):
        self.ws = ws
        cfg = ws.settings
        self.m = cp_model.CpModel()
        self.sports = {s.id: s for s in ws.sports}
        self.places = {p.id: p for p in ws.places}
        self.courses = courses(ws)
        self.issues: list[Issue] = []
        self.x: dict[tuple[str, str, int, str], cp_model.IntVar] = {}
        self.z: dict[tuple[int, str, str, str], cp_model.IntVar] = {}
        self.miss: dict[tuple[int, str], cp_model.IntVar] = {}
        self.winter: dict[tuple[str, str], cp_model.IntVar] = {}
        self.shared: list = []
        self.repeats: list = []
        self.prio: list = []
        # at[cours, segment] -> [(sport, lieu, variable)]
        self.at: dict[tuple[int, str], list] = {}
        winter = set(cfg.winter_segments) if cfg.winter_rule != "off" else set()

        by_class: dict[str, list[tuple[int, Course]]] = {}
        for qi, q in enumerate(self.courses):
            by_class.setdefault(q.cls.id, []).append((qi, q))
        ignored: dict[tuple[str, str], list[str]] = {}
        for mine in by_class.values():
            self._class(mine, winter, ignored)
        for (lid, sid), names in ignored.items():
            level = next(lv.name for lv in ws.levels if lv.id == lid)
            self.issues.append(issue("sport_unusable", severity="warning", target=sid, target_type="sport",
                                     sport=self.sports[sid].name, level=level, classes=", ".join(names)))
        self._together()
        self._capacity()

    # ------------------------------------------------------------ une classe

    def _options(self, q: Course, sid: str, segs: list[str], winter: set[str]) -> list[Place]:
        """Lieux possibles pour ce cours et ce sport pendant ces segments."""
        out = []
        who = {o.teacher.id for o in self.courses if o.cls.id == q.cls.id and o.meets(q)}  # co-intervention comprise
        for pid in dict.fromkeys(self.sports[sid].place_ids):
            place = self.places.get(pid)
            if place is None or not can_teach(self.ws, who, q.teacher.place_ids, self.sports[sid], place, q.day):
                continue
            if place.outdoor and self.ws.settings.winter_rule == "hard" and winter.intersection(segs):
                continue
            if self.sports[sid].barrette and place.capacity < self.ws.settings.barrette_min_groups:
                continue
            if all(seg in place.availability.get(slot, []) for slot in q.slots for seg in segs):
                out.append(place)
        return out

    def _partners(self, q: Course) -> list[int]:
        """Cours d'autres classes du même niveau, exactement au même moment, avec un autre professeur (barrette)."""
        return [i for i, o in enumerate(self.courses)
                if o.level.id == q.level.id and o.cls.id != q.cls.id and o.teacher.id != q.teacher.id
                and o.day == q.day and set(q.rows) <= set(o.rows) and set(q.weeks) <= set(o.weeks)]

    def _class(self, mine: list[tuple[int, Course]], winter: set[str], ignored: dict) -> None:
        m, cfg = self.m, self.ws.settings
        cls, lv = mine[0][1].cls, mine[0][1].level
        periods = MODE_PERIODS[lv.mode]
        acts = sorted({q.act for _, q in mine})
        options = {(qi, p, s): self._options(q, s, PERIODS[p], winter)
                   for qi, q in mine for p in periods for s in dict.fromkeys(lv.sport_ids) if s in self.sports}

        def fits(s: str) -> bool:
            """Le sport tient-il pour tous les cours d'au moins une activité d'au moins une période ?"""
            def ok(qi: int, q: Course, p: str) -> bool:
                pair = not self.sports[s].barrette or len(self._partners(q)) >= cfg.barrette_min_groups - 1
                return pair and bool(options[qi, p, s])
            return any(all(ok(qi, q, p) for qi, q in mine if q.act == k) for p in periods for k in acts)

        known = [s for s in dict.fromkeys(lv.sport_ids) if s in self.sports]
        sports = [s for s in known if fits(s)]
        for s in known:
            if s not in sports:
                ignored.setdefault((lv.id, s), []).append(cls.name)
        needed = len(periods) * len(acts)
        if not sports:
            self.issues.append(issue("class_no_sport", target=cls.id, target_type="level", level=cls.name))
            return
        if len(sports) < needed:
            self.issues.append(issue("few_sports", severity="warning" if cfg.allow_repeat else "error", target=lv.id,
                                     target_type="level", level=cls.name, count=len(sports), periods=needed))
        priority = [s for s in sports if self.sports[s].priority]
        if cfg.priority_required and len(priority) > needed:
            self.issues.append(issue("too_many_priority", target=lv.id, target_type="level", level=cls.name,
                                     count=len(priority), periods=needed))
            return

        for p in periods:
            for k in acts:
                for s in sports:
                    self.x[cls.id, p, k, s] = m.new_bool_var("")
                m.add_exactly_one(self.x[cls.id, p, k, s] for s in sports)
            if len(sports) >= len(acts):  # une activité différente à chaque séance
                for s in sports:
                    m.add_at_most_one(self.x[cls.id, p, k, s] for k in acts)
        for s in sports:
            used = sum(self.x[cls.id, p, k, s] for p in periods for k in acts)
            if len(sports) >= needed:
                m.add(used <= 1)
            else:  # pas assez de sports : on en répète le moins possible
                again = m.new_int_var(0, needed, "")
                m.add(again >= used - 1)
                self.repeats.append(again)
            if s in priority:
                if cfg.priority_required:
                    m.add(used >= 1)
                else:
                    done = m.new_bool_var("")
                    m.add(done <= used)
                    self.prio.append(done)

        for p in periods:
            cold = winter.intersection(PERIODS[p])
            outside = []
            for qi, q in mine:
                found = []
                for s in sports:
                    zs = []
                    for place in options[qi, p, s]:
                        z = self.z[qi, p, s, place.id] = m.new_bool_var("")
                        zs.append(z)
                        for seg in PERIODS[p]:
                            self.at.setdefault((qi, seg), []).append((s, place.id, z))
                        if place.outdoor and cold:
                            outside.append(z)
                    m.add(sum(zs) <= self.x[cls.id, p, q.act, s])
                    found += zs
                miss = self.miss[qi, p] = m.new_bool_var("")
                m.add_exactly_one([*found, miss])
            if outside:
                v = self.winter[cls.id, p] = m.new_bool_var("")
                m.add_max_equality(v, outside)

    # ------------------------------------------------------------ entre classes

    def _together(self) -> None:
        """Un professeur qui a deux classes en même temps les garde ensemble : même sport, même lieu. Pareil pour
        deux professeurs qui ont la même classe à la même heure (co-intervention).
        Un sport en barrette réunit au moins ``barrette_min_groups`` classes du niveau dans le même lieu."""
        m = self.m
        self.group = list(range(len(self.courses)))  # cours réunis -> numéro du premier
        for i, a in enumerate(self.courses):
            for j in range(i + 1, len(self.courses)):
                b = self.courses[j]
                if (a.teacher.id != b.teacher.id and a.cls.id != b.cls.id) or not a.meets(b):
                    continue
                old, new = self.group[j], self.group[i]
                self.group = [new if g == old else g for g in self.group]
                for seg in SEGMENTS:
                    left = {(s, pl): z for s, pl, z in self.at.get((i, seg), [])}
                    right = {(s, pl): z for s, pl, z in self.at.get((j, seg), [])}
                    for key in left.keys() | right.keys():
                        m.add(left.get(key, 0) == right.get(key, 0))
        need = self.ws.settings.barrette_min_groups - 1
        for (qi, p, s, pid), z in self.z.items():
            if not self.sports[s].barrette:
                continue
            partners = self._partners(self.courses[qi])
            for seg in PERIODS[p]:
                same = [o for i in partners for s2, pl2, o in self.at.get((i, seg), []) if (s2, pl2) == (s, pid)]
                m.add(sum(same) >= need * z)

    def _capacity(self) -> None:
        """Un lieu accueille au plus ``capacity`` cours à la fois (des classes réunies comptent pour un cours)."""
        m, cfg = self.m, self.ws.settings
        load: dict[tuple, dict[int, list]] = {}
        level_load: dict[tuple, dict[int, list]] = {}
        for (qi, seg), terms in self.at.items():
            q = self.courses[qi]
            for s, pid, z in terms:
                for week in q.weeks:
                    for r in q.rows:
                        key = (pid, week, q.day, r, seg)
                        load.setdefault(key, {}).setdefault(self.group[qi], []).append((qi, z))
                        if not self.sports[s].barrette:
                            level_load.setdefault((*key, q.level.id), {}).setdefault(self.group[qi], []).append((qi, z))

        def heads(groups: dict[int, list]) -> list:
            # classes réunies : comptées une fois (elles sont toujours ensemble)
            return [z for terms in groups.values() for qi, z in terms if qi == min(i for i, _ in terms)]

        done: set[tuple] = set()
        for (pid, *_), groups in load.items():
            zs = heads(groups)
            cap = self.places[pid].capacity
            sig = (cap, *sorted(z.index for z in zs))
            if len(groups) > cap and sig not in done:
                done.add(sig)
                m.add(sum(zs) <= cap)
        if cfg.separate_places_rule == "off":
            return
        done.clear()
        for (pid, *_), groups in level_load.items():
            zs = heads(groups)
            sig = tuple(sorted(z.index for z in zs))
            if len(groups) < 2 or self.places[pid].capacity < 2 or sig in done:
                continue
            done.add(sig)
            if cfg.separate_places_rule == "hard":
                m.add(sum(zs) <= 1)
            else:
                extra = m.new_int_var(0, len(zs), "")
                m.add(extra >= sum(zs) - 1)
                self.shared.append(extra)

    # ------------------------------------------------------------ objectif et lecture

    def costs(self) -> list:
        """Du plus grave au moins grave."""
        return [sum(self.miss.values()), sum(self.winter.values()), sum(self.shared), -sum(self.prio),
                sum(self.repeats)]

    def extract(self, solver, index: int) -> Solution:
        plan: dict[str, dict[str, list[str]]] = {}
        chosen: dict[tuple[str, str, int], str] = {}
        for (cid, p, k, s), var in self.x.items():
            if solver.value(var):
                plan.setdefault(cid, {}).setdefault(p, []).append(s)
                chosen[cid, p, k] = s
        where = {(qi, p): pid for (qi, p, _, pid), z in self.z.items() if solver.value(z)}
        rows = self.ws.timetable.rows  # type: ignore[union-attr]
        assignments = []
        for qi, q in enumerate(self.courses):
            for p in MODE_PERIODS[q.level.mode]:
                for week in q.weeks:
                    assignments.append(Assignment(
                        slotId=q.slots[0], levelId=q.level.id, classId=q.cls.id, session=q.k, week=week, day=q.day,
                        row=q.row, span=q.span, minutes=sum(rows[r].minutes for r in q.rows), period=p,
                        sportId=chosen[q.cls.id, p, q.act],
                        placements=[Placement(placeId=where[qi, p], groups=1, teacherIds=[q.teacher.id])]))
        return Solution(index=index, plan=plan, weeks=self.weeks, assignments=self._merge(assignments),
                        violations=self._violations(solver, assignments))

    @property
    def weeks(self) -> int:
        return 1 if all(q.lesson.week == "all" for q in self.courses) else 2

    def _merge(self, assignments: list[Assignment]) -> list[Assignment]:
        """Sans semaine A/B, une seule semaine suffit."""
        return assignments if self.weeks == 2 else [a for a in assignments if a.week == 0]

    def _violations(self, solver, assignments: list[Assignment]) -> list[Violation]:
        out = []
        names = {c.id: c.name for c in self.ws.classes}
        for (cid, p), v in self.winter.items():
            if solver.value(v):
                pids = sorted({a.placements[0].place_id for a in assignments if a.class_id == cid and a.period == p
                               and self.places[a.placements[0].place_id].outdoor})
                params = {"level": names[cid], "place": ", ".join(self.places[x].name for x in pids), "period": p}
                out.append(Violation(rule="winter_outdoor", period=p, placeId=pids[0], params=params,
                                     message=render("winter_outdoor", params)))
        if any(solver.value(v) for v in self.shared):
            groups: dict[tuple, set[str]] = {}
            for a in assignments:
                if not self.sports[a.sport_id].barrette:
                    for r in range(a.row, a.row + a.span):
                        for seg in PERIODS[a.period]:
                            groups.setdefault((a.level_id, a.placements[0].place_id, a.week, a.day, r, seg),
                                              set()).add(a.placements[0].teacher_ids[0])
            levels = {lv.id: lv.name for lv in self.ws.levels}
            pairs = dict.fromkeys((lid, pid) for (lid, pid, *_), who in groups.items() if len(who) > 1)
            for lid, pid in pairs:
                params = {"level": levels[lid], "place": self.places[pid].name}
                out.append(Violation(rule="same_level_place", levelId=lid, placeId=pid, params=params,
                                     message=render("same_level_place", params)))
        return out


def _blocked(model: _Fixed, solver) -> list[Issue]:
    """Un message par cours sans lieu : professeur, classe, jour, heure, période."""
    tt = model.ws.timetable
    out = []
    for (qi, p), var in model.miss.items():
        if not solver.value(var):
            continue
        q = model.courses[qi]
        busy = Counter(o.teacher.id for o in model.courses if o.meets(q))
        out.append(issue("course_no_place", target=q.teacher.id, target_type="teacher", teacher=q.teacher.name,
                         level=q.cls.name, day=tt.days[q.day], time=tt.rows[q.row].start,  # type: ignore[union-attr]
                         period=p, count=len(busy)))
    return out


def _fits_without_priority(ws: Workspace) -> bool:
    """Tout tiendrait-il si les sports prioritaires n'étaient pas obligatoires pour chaque classe ?"""
    if not any(sp.priority for sp in ws.sports):
        return False
    model = _Fixed(ws.model_copy(update={"settings": ws.settings.model_copy(update={"priority_required": False})}))
    model.m.add(sum(model.miss.values()) == 0)
    return _solver(ws.settings.time_limit / 2).solve(model.m) in (cp_model.OPTIMAL, cp_model.FEASIBLE)


def _solver(limit: float, seed: int = 0) -> cp_model.CpSolver:
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.1, limit)
    solver.parameters.random_seed = seed
    return solver


def solve_fixed(ws: Workspace, issues: list[Issue]) -> SolveResult:
    model = _Fixed(ws)
    issues = issues + model.issues
    if any(i.severity == "error" for i in issues):
        return SolveResult(status="infeasible", issues=issues)

    cfg = ws.settings
    # poids : une règle ne cède jamais au profit d'une règle moins importante
    costs = model.costs()
    weights = [10**12, 10**8, 10**5, 10**3, 1]
    model.m.minimize(sum(w * c for w, c in zip(weights, costs, strict=True)))
    solver = _solver(cfg.time_limit)
    if solver.solve(model.m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return SolveResult(status="infeasible", issues=issues + [issue("no_solution", target_type="place")])
    blocked = _blocked(model, solver)
    if blocked:
        if cfg.priority_required and _fits_without_priority(ws):
            names = ", ".join(sp.name for sp in ws.sports if sp.priority)
            blocked.insert(0, issue("priority_overload", target_type="sport", sports=names))
        return SolveResult(status="infeasible", issues=blocked + issues)

    best = [solver.value(c) for c in costs]
    solutions = [model.extract(solver, 0)]
    # variantes de même qualité, volontairement différentes les unes des autres
    for cost, value in zip(costs, best, strict=True):
        model.m.add(cost <= value)
    rng = random.Random(1)
    seen = {_key(solutions[0])}
    deadline, repeats = time.monotonic() + cfg.time_limit, 0
    wanted = min(cfg.max_solutions, MAX_VARIANTS)
    while len(solutions) < wanted and repeats < 5 and time.monotonic() < deadline:
        model.m.minimize(sum(rng.randint(0, 20) * v for v in [*model.x.values(), *model.z.values()]))
        solver = _solver(min(1.0, deadline - time.monotonic()), len(solutions))
        found = solver.solve(model.m) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        sol = model.extract(solver, len(solutions)) if found else None
        if sol is None or _key(sol) in seen:
            repeats += 1
            continue
        seen.add(_key(sol))
        solutions.append(sol)

    broken = best[1] + best[2]
    if broken:
        issues = issues + [issue("relaxed", severity="warning", count=broken)]
    return SolveResult(status="relaxed" if broken else "ok", solutions=solutions, totalFound=len(solutions),
                       truncated=len(solutions) >= wanted, issues=issues)


def _key(sol: Solution) -> tuple:
    return tuple((a.class_id, a.session, a.period, a.sport_id, a.placements[0].place_id) for a in sol.assignments)

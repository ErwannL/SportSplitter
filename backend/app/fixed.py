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

import time
from collections import Counter
from dataclasses import dataclass

from ortools.sat.python import cp_model

from . import capacity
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


def lateness(ws: Workspace, x: dict[tuple[str, str, int, str], cp_model.IntVar]) -> cp_model.LinearExprT:
    """Retard des sports prioritaires dans l'année : 0 si toutes les classes les font dès la première période."""
    first = {s.id for s in ws.sports if s.priority}
    return sum((int(p[1:]) - 1) * var for (_, p, _, s), var in x.items() if s in first)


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
    def __init__(self, ws: Workspace, spare: bool = False):
        self.ws = ws
        self.spare = spare  # en dernier recours : un cours isolé peut faire un autre sport de son niveau
        cfg = ws.settings
        self.m = cp_model.CpModel()
        self.sports = {s.id: s for s in ws.sports}
        self.places = {p.id: p for p in ws.places}
        self.courses = courses(ws)
        self.issues: list[Issue] = []
        self.x: dict[tuple[str, str, int, str], cp_model.IntVar] = {}
        self.z: dict[tuple[int, str, str, str], cp_model.IntVar] = {}
        self.miss: dict[tuple[int, str], cp_model.IntVar] = {}
        self.other: dict[tuple[int, str], cp_model.IntVar] = {}  # ce cours fait exceptionnellement un autre sport
        self.free: dict[tuple[int, str], cp_model.IntVar] = {}  # … sans suivre le remplacement choisi pour ce sport
        self.winter: dict[tuple[str, str], cp_model.IntVar] = {}
        self.again: list = []  # sports refaits alors que le niveau en a assez : ses autres lieux sont pleins
        self.repeats: list = []  # répétitions inévitables : moins de sports que de périodes
        self.prio: list = []
        self.alone: list = []  # barrette : cours faits seul alors qu'une autre classe a cours au même moment
        # at[cours, segment] -> [(sport, lieu, variable)]
        self.at: dict[tuple[int, str], list] = {}
        winter = set(cfg.winter_segments) if cfg.winter_rule != "off" else set()

        by_class: dict[str, list[tuple[int, Course]]] = {}
        for qi, q in enumerate(self.courses):
            by_class.setdefault(q.cls.id, []).append((qi, q))
        # les horaires sont fixés : une classe sans partenaire possible fait le sport en barrette seule
        self.paired = {s.id: self._pairs(s.id, by_class) for s in ws.sports if s.barrette}
        self.few: dict[tuple[str, int, int], list[str]] = {}
        ignored: dict[tuple[str, str, str], list[str]] = {}
        for mine in by_class.values():
            self._class(mine, winter, ignored)
        for (lid, sid, why), names in ignored.items():
            level = next(lv.name for lv in ws.levels if lv.id == lid)
            self.issues.append(issue(why, severity="warning", target=sid, target_type="sport", level=level,
                                     sport=self.sports[sid].name, classes=", ".join(names), count=cfg.barrette_min_groups))
        for (lid, count, needed), names in self.few.items():  # une ligne par niveau, pas une par classe
            self.issues.append(issue("few_sports", severity="warning" if cfg.allow_repeat else "error", target=lid,
                                     target_type="level", level=", ".join(names), count=count, periods=needed))
        for sp in ws.sports:
            if sp.barrette and (names := self._lonely(sp.id, by_class)):
                self.issues.append(issue("barrette_never", severity="warning", target=sp.id, target_type="sport",
                                         sport=sp.name, classes=", ".join(names)))
        self._together()
        self._capacity()

    def _lonely(self, sid: str, by_class: dict) -> list[str]:
        """Classes jamais en barrette, quoi qu'on fasse : aucune autre classe de ce sport n'a cours au même moment."""
        mixed = self.sports[sid].barrette_mixed
        does = [q for q in self.courses if sid in q.level.sport_ids]
        return sorted(mine[0][1].cls.name for mine in by_class.values() if sid in mine[0][1].level.sport_ids and not any(
            q.meets(o) and o.cls.id != q.cls.id and o.teacher.id != q.teacher.id and (mixed or o.level.id == q.level.id)
            for _, q in mine for o in does))

    # ------------------------------------------------------------ une classe

    def _options(self, q: Course, sid: str, segs: list[str], winter: set[str]) -> list[Place]:
        """Lieux possibles pour ce cours et ce sport pendant ces segments."""
        out = []
        who = {o.teacher.id for o in self.courses if o.cls.id == q.cls.id and o.meets(q)}  # co-intervention comprise
        for pid in dict.fromkeys(self.sports[sid].place_ids):
            place = self.places.get(pid)
            if place is None or not can_teach(self.ws, who, q.teacher.place_ids, self.sports[sid], place, q.day):
                continue
            if (place.outdoor and not self.sports[sid].winter_ok and self.ws.settings.winter_rule == "hard"
                    and winter.intersection(segs)):
                continue
            if q.cls.id in self.paired.get(sid, ()) and capacity.least(place, sid, q.slots) < self.ws.settings.barrette_min_groups:
                continue
            if all(seg in place.availability.get(slot, []) for slot in q.slots for seg in segs):
                out.append(place)
        return out

    def _solo(self, q: Course, sid: str) -> bool:
        """Le professeur de ce cours refuse-t-il la barrette pour ce sport ? (lui, ou celui qui est avec lui)"""
        return self.sports[sid].barrette and any(sid in o.teacher.solo_sport_ids for o in self.courses
                                                 if o.cls.id == q.cls.id and o.meets(q))

    def _partners(self, q: Course, sid: str) -> list[int]:
        """Cours d'autres classes, exactement au même moment, avec un autre professeur (barrette). Du même niveau, ou
        de tout niveau qui fait ce sport si la barrette mélange les niveaux."""
        if self._solo(q, sid):
            return []
        mixed = self.sports[sid].barrette_mixed
        return [i for i, o in enumerate(self.courses)
                if not self._solo(o, sid) and (o.level.id == q.level.id or mixed) and o.cls.id != q.cls.id and o.teacher.id != q.teacher.id
                and o.day == q.day and set(q.rows) <= set(o.rows) and set(q.weeks) <= set(o.weeks)]

    def _paired(self, qi: int, sid: str, among: set[str]) -> bool:
        """Assez d'autres classes, parmi ``among``, pour faire ce sport en barrette pendant ce cours ?"""
        others = {self.courses[i].cls.id for i in self._partners(self.courses[qi], sid)}
        return len(others & among) >= self.ws.settings.barrette_min_groups - 1

    def _pairs(self, sid: str, by_class: dict) -> set[str]:
        """Classes qui peuvent faire ce sport en barrette : à tous les cours concernés, une autre classe,
        qui le peut elle aussi, a cours au même moment."""
        left = {cid for cid, mine in by_class.items() if sid in mine[0][1].level.sport_ids}
        while True:
            kept = {cid for cid in left
                    if any(all(self._paired(qi, sid, left) for qi, q in by_class[cid] if q.act == k)
                           for k in {q.act for _, q in by_class[cid]})}
            if kept == left:
                return kept
            left = kept

    def _why(self, sid: str, cid: str) -> str:
        """Raison pour laquelle une classe ne peut jamais faire ce sport."""
        sp = self.sports[sid]
        if cid not in self.paired.get(sid, ()):
            return "sport_unusable"
        room = max((capacity.limit(p, sid, c.slot_id) for p in self.ws.places if p.id in sp.place_ids
                    for c in self.ws.timetable.cells), default=0)  # type: ignore[union-attr]
        return "barrette_capacity" if room < self.ws.settings.barrette_min_groups else "sport_unusable"

    def _backups(self, level: Level) -> dict[str, list[str]]:
        """Sport de remplacement -> sports de ce niveau qu'il remplace. Une barrette ne dépanne pas une classe seule."""
        out: dict[str, list[str]] = {}
        for sid in dict.fromkeys(level.sport_ids):
            other = self.sports.get(self.sports[sid].backup_id or "") if sid in self.sports else None
            if other and other.id != sid and not other.barrette:
                out.setdefault(other.id, []).append(sid)
        return out

    def _class(self, mine: list[tuple[int, Course]], winter: set[str], ignored: dict) -> None:
        m, cfg = self.m, self.ws.settings
        cls, lv = mine[0][1].cls, mine[0][1].level
        periods = MODE_PERIODS[lv.mode]
        acts = sorted({q.act for _, q in mine})
        backup = self._backups(lv) if self.spare else {}
        options = {(qi, p, s): self._options(q, s, PERIODS[p], winter)
                   for qi, q in mine for p in periods for s in dict.fromkeys([*lv.sport_ids, *backup]) if s in self.sports}

        def fits(s: str) -> bool:
            """Le sport tient-il pour tous les cours d'au moins une activité d'au moins une période ?"""
            def ok(qi: int, p: str) -> bool:
                pair = cls.id not in self.paired.get(s, ()) or self._paired(qi, s, self.paired[s])
                return pair and bool(options[qi, p, s])
            return any(all(ok(qi, p) for qi, q in mine if q.act == k) for p in periods for k in acts)

        known = [s for s in dict.fromkeys(lv.sport_ids) if s in self.sports]
        sports = [s for s in known if fits(s)]
        for s in known:
            if s not in sports:
                ignored.setdefault((lv.id, s, self._why(s, cls.id)), []).append(cls.name)
        needed = len(periods) * len(acts)
        if not sports:
            self.issues.append(issue("class_no_sport", target=cls.id, target_type="level", level=cls.name))
            return
        if len(sports) < needed:
            self.few.setdefault((lv.id, len(sports), needed), []).append(cls.name)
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
            if len(sports) >= needed and not cfg.allow_repeat:
                m.add(used <= 1)
            else:  # on en répète le moins possible
                again = m.new_int_var(0, needed, "")
                m.add(again >= used - 1)
                (self.again if len(sports) >= needed else self.repeats).append(again)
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
                other = self.other[qi, p] = m.new_bool_var("")
                planned = {s: m.new_bool_var("") for s in backup}  # le remplacement choisi pour le sport de la période
                free = self.free[qi, p] = m.new_bool_var("")  # aucun remplacement choisi, ou pas possible non plus
                m.add(other == free + sum(planned.values()))
                for s, can in planned.items():
                    m.add(can <= sum(self.x[cls.id, p, q.act, o] for o in backup[s] if o in sports))
                if not self.spare:
                    m.add(other == 0)
                for s in dict.fromkeys([*sports, *backup]):
                    zs = []
                    for place in options[qi, p, s]:
                        z = self.z[qi, p, s, place.id] = m.new_bool_var("")
                        zs.append(z)
                        for seg in PERIODS[p]:
                            self.at.setdefault((qi, seg), []).append((s, place.id, z))
                        if place.outdoor and cold and not self.sports[s].winter_ok:
                            outside.append(z)
                    does = self.x.get((cls.id, p, q.act, s), 0) + planned.get(s, 0)
                    m.add(sum(zs) <= (does if self.sports[s].barrette or s not in sports else does + free))
                    found += zs
                miss = self.miss[qi, p] = m.new_bool_var("")
                m.add_exactly_one([*found, miss])
            for k in acts:  # la classe fait quand même son sport à un autre cours de la période
                m.add_at_least_one(~self.other[qi, p] for qi, q in mine if q.act == k)
            if outside:
                v = self.winter[cls.id, p] = m.new_bool_var("")
                m.add_max_equality(v, outside)

    # ------------------------------------------------------------ entre classes

    def _together(self) -> None:
        """Un professeur qui a deux classes en même temps les garde ensemble : même sport, même lieu. Pareil pour
        deux professeurs qui ont la même classe à la même heure (co-intervention).
        Un sport en barrette réunit au moins ``barrette_min_groups`` classes dans le même lieu. Une classe
        qui n'a pas de partenaire à toutes ses heures est réunie avec d'autres autant que possible."""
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
        self._apart()
        need = self.ws.settings.barrette_min_groups - 1
        for (qi, p, s, pid), z in self.z.items():
            if not self.sports[s].barrette:
                continue
            always = self.courses[qi].cls.id in self.paired[s]
            partners = self._partners(self.courses[qi], s)
            for seg in PERIODS[p]:
                same = [o for i in partners for s2, pl2, o in self.at.get((i, seg), []) if (s2, pl2) == (s, pid)]
                if always:
                    m.add(sum(same) >= need * z)
                elif len(same) >= need:  # pas de partenaire à toutes ses heures : ensemble quand ça tombe bien
                    self.alone.append(m.new_bool_var(""))
                    m.add(sum(same) >= need * (z - self.alone[-1]))

    def _apart(self) -> None:
        """Un professeur qui refuse la barrette pour un sport n'y a jamais une autre classe avec lui."""
        for i, a in enumerate(self.courses):
            for j, b in enumerate(self.courses):
                if self.group[i] == self.group[j] or not a.meets(b):
                    continue
                for seg in SEGMENTS:
                    theirs = {(s, pl): z for s, pl, z in self.at.get((j, seg), [])}
                    for s, pl, z in self.at.get((i, seg), []):
                        if (s, pl) in theirs and self._solo(a, s):
                            self.m.add_at_most_one(z, theirs[s, pl])

    def _capacity(self) -> None:
        """Un lieu accueille plus ou moins de classes selon le sport et l'heure (voir ``capacity.py``). Des classes
        réunies avec le même professeur comptent pour une seule."""
        cells = capacity.slot_ids(self.ws)
        load: dict[tuple, dict[int, list]] = {}
        for (qi, seg), terms in self.at.items():
            q = self.courses[qi]
            for s, pid, z in terms:
                for week in q.weeks:
                    for r in q.rows:
                        load.setdefault((pid, week, q.day, r, seg), {}).setdefault(self.group[qi], []).append((qi, s, z))
        done: set[tuple] = set()
        for (pid, _, day, r, _), groups in load.items():
            place, slot = self.places[pid], cells[day, r]
            size = capacity.whole(place, slot)
            # classes réunies : comptées une fois (elles sont toujours ensemble)
            parts = [(size // capacity.limit(place, s, slot), z) for terms in groups.values()
                     for qi, s, z in terms if qi == min(i for i, _, _ in terms)]
            sig = (size, *sorted((part, z.index) for part, z in parts))
            if len(groups) > 1 and sig not in done:
                done.add(sig)
                self.m.add(sum(part * z for part, z in parts) <= size)

    # ------------------------------------------------------------ objectif et lecture

    def costs(self) -> list:
        """Du plus grave au moins grave. Un sport prioritaire obligatoire passe avant l'hiver : le plus tôt possible
        dans l'année. S'il est seulement préféré, il faut d'abord qu'il soit fait."""
        late, winter, prio = lateness(self.ws, self.x), sum(self.winter.values()), -sum(self.prio)
        order = [late, winter, prio] if self.ws.settings.priority_required else [winter, prio, late]
        return [sum(self.miss.values()), sum(self.again), *order, sum(self.repeats)]

    def odd(self):
        """Cours qui font exceptionnellement un autre sport : d'abord celui choisi comme remplacement, puis le moins de
        séances possible, puis le plus tard possible dans l'année (la classe a déjà fait ses autres sports)."""
        return 10**6 * sum(self.free.values()) + sum((100 * len(self.courses[qi].weeks) * len(PERIODS[p]) + 4 - int(PERIODS[p][-1][1:])) * v
                   for (qi, p), v in self.other.items())

    def far(self):
        """Lieux par ordre de préférence : 0 pour le premier de la liste du sport, 1 pour le deuxième…"""
        return sum(self.sports[s].place_ids.index(pid) * z for (_, _, s, pid), z in self.z.items())

    def extract(self, solver, index: int) -> Solution:
        plan: dict[str, dict[str, list[str]]] = {}
        chosen: dict[tuple[str, str, int], str] = {}
        for (cid, p, k, s), var in self.x.items():
            if solver.value(var):
                plan.setdefault(cid, {}).setdefault(p, []).append(s)
                chosen[cid, p, k] = s
        where = {(qi, p): (s, pid) for (qi, p, s, pid), z in self.z.items() if solver.value(z)}
        rows = self.ws.timetable.rows  # type: ignore[union-attr]
        assignments = []
        for qi, q in enumerate(self.courses):
            for p in MODE_PERIODS[q.level.mode]:
                (sid, pid), usual = where[qi, p], chosen[q.cls.id, p, q.act]
                for week in q.weeks:
                    assignments.append(Assignment(
                        slotId=q.slots[0], levelId=q.level.id, classId=q.cls.id, session=q.k, week=week, day=q.day,
                        row=q.row, span=q.span, minutes=sum(rows[r].minutes for r in q.rows), period=p,
                        sportId=sid, insteadOf=usual if usual != sid else None,
                        placements=[Placement(placeId=pid, teacherIds=[q.teacher.id])]))
        return Solution(index=index, plan=plan, weeks=self.weeks, assignments=self._merge(assignments),
                        violations=self._violations(solver, assignments, plan))

    @property
    def weeks(self) -> int:
        return 1 if all(q.lesson.week == "all" for q in self.courses) else 2

    def _merge(self, assignments: list[Assignment]) -> list[Assignment]:
        """Sans semaine A/B, une seule semaine suffit."""
        return assignments if self.weeks == 2 else [a for a in assignments if a.week == 0]

    def _violations(self, solver, assignments: list[Assignment], plan: dict) -> list[Violation]:
        out = []
        names, tt = {c.id: c.name for c in self.ws.classes}, self.ws.timetable
        for a in assignments:
            if a.instead_of:
                params = {"level": names[a.class_id], "sport": self.sports[a.sport_id].name, "usual": self.sports[a.instead_of].name,
                          "day": tt.days[a.day], "time": tt.rows[a.row].start, "period": a.period,  # type: ignore[union-attr]
                          "place": self.places[a.placements[0].place_id].name}
                if all(v.params != params for v in out):  # une seule fois pour les semaines A et B
                    out.append(Violation(rule="other_sport", period=a.period, sportId=a.instead_of, params=params,
                                         message=render("other_sport", params)))
        for (cid, p), v in self.winter.items():
            if solver.value(v):
                pids = sorted({a.placements[0].place_id for a in assignments if a.class_id == cid and a.period == p
                               and self.places[a.placements[0].place_id].outdoor and not self.sports[a.sport_id].winter_ok})
                params = {"level": names[cid], "place": ", ".join(self.places[x].name for x in pids), "period": p}
                out.append(Violation(rule="winter_outdoor", period=p, placeId=pids[0], params=params,
                                     message=render("winter_outdoor", params)))
        if any(solver.value(v) for v in self.again):
            for cid, by_period in plan.items():
                chosen = [s for sids in by_period.values() for s in sids]
                offered = {s for c, _, _, s in self.x if c == cid}
                for sid in dict.fromkeys(chosen) if len(offered) >= len(chosen) else ():
                    if chosen.count(sid) > 1:
                        params = {"level": names[cid], "sport": self.sports[sid].name}
                        out.append(Violation(rule="sport_again", params=params, message=render("sport_again", params)))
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


def _fits(ws: Workspace, **changes) -> bool:
    """Tout tiendrait-il avec ces changements ?"""
    model = _Fixed(ws.model_copy(update=changes))
    if any(i.severity == "error" for i in model.issues):
        return False
    model.m.add(sum(model.miss.values()) == 0)
    return _solver(ws.settings.time_limit / 4).solve(model.m) in (cp_model.OPTIMAL, cp_model.FEASIBLE)


def _culprit(ws: Workspace) -> list[Issue]:
    """Le choix qui rend tout impossible, si un seul suffit : une barrette refusée, ou un sport obligatoire."""
    solo = {s for x in ws.teachers for s in x.solo_sport_ids}
    if solo and _fits(ws, teachers=[x.model_copy(update={"solo_sport_ids": []}) for x in ws.teachers]):
        who = ", ".join(x.name for x in ws.teachers if x.solo_sport_ids)
        return [issue("solo_overload", target_type="teacher", teachers=who,
                      sports=", ".join(sp.name for sp in ws.sports if sp.id in solo))]
    must = [sp.name for sp in ws.sports if sp.priority]
    if must and ws.settings.priority_required and _fits(ws, settings=ws.settings.model_copy(update={"priority_required": False})):
        return [issue("priority_overload", target_type="sport", sports=", ".join(must))]
    return []


def _ways(ws: Workspace, model: _Fixed, solver) -> list[Issue]:
    """Un seul changement qui débloque tout, essayé pour de vrai : une classe de plus à la fois pour un sport dans un
    lieu, ou un sport de plus pour un niveau. Au plus trois idées."""
    stuck = [model.courses[qi] for (qi, _), var in model.miss.items() if solver.value(var)]
    levels = {q.level.id: q.level for q in model.courses if any(q.meets(o) for o in stuck)}
    rank = {lv.id: i for i, lv in enumerate(ws.levels)}
    rooms, more = [], []
    for sp in ws.sports:
        if any(sp.id in lv.sport_ids for lv in levels.values()):
            for place in (model.places[pid] for pid in sp.place_ids if pid in model.places):
                size = place.sport_capacity.get(sp.id, place.capacity)
                if size < place.capacity:  # le lieu est assez grand, c'est ce sport qui y est limité
                    wider = place.model_copy(update={"sport_capacity": {**place.sport_capacity, sp.id: size + 1}})
                    rooms.append(({"places": [wider if p.id == place.id else p for p in ws.places]}, issue(
                        "way_room", target=place.id, target_type="place", sport=sp.name, place=place.name, count=size + 1)))
        for lv in levels.values():
            if sp.id not in lv.sport_ids:
                richer = lv.model_copy(update={"sport_ids": [*lv.sport_ids, sp.id]})
                # d'abord un sport d'un niveau voisin : un 3e fait plutôt un sport de 4e que de 6e
                near = min((abs(rank[x.id] - rank[lv.id]) for x in ws.levels if sp.id in x.sport_ids), default=len(rank))
                more.append((near, len(more), {"levels": [richer if x.id == lv.id else x for x in ws.levels]}, issue(
                    "way_sport", target=lv.id, target_type="level", sport=sp.name, level=lv.name)))
    out: list[Issue] = []
    deadline = time.monotonic() + ws.settings.time_limit
    for changes, idea in [*rooms, *(x[2:] for x in sorted(more, key=lambda x: x[:2]))]:
        if len(out) == 3 or time.monotonic() > deadline:
            break
        if _fits(ws, **changes):
            out.append(idea)
    return out


def _rescue(ws: Workspace):
    """Les horaires ne bougent jamais : quand des cours n'ont aucun lieu pour leur sport, ils font un autre sport de leur
    niveau, ou celui choisi comme remplacement. Seulement de rares cours (un sur vingt au plus) ; au-delà, ce sont les
    données qui sont à revoir."""
    model = _Fixed(ws, spare=True)
    model.m.add(sum(model.miss.values()) == 0)
    model.m.add(20 * sum(model.other.values()) <= len(model.other))
    model.m.minimize(model.odd())
    solver = _solver(ws.settings.time_limit)
    if solver.solve(model.m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    model.m.add(model.odd() <= solver.value(model.odd()))
    return model, solver


def _solver(limit: float, seed: int = 0) -> cp_model.CpSolver:
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.1, limit)
    solver.parameters.random_seed = seed
    # huit recherches différentes : bien plus rapide, même sur un serveur qui n'a qu'un demi-processeur
    solver.parameters.num_workers = 8
    return solver


def _improve(model: _Fixed, solver, goal, limit: float):
    """Repart du planning déjà trouvé et le rapproche de ``goal``. Rend le meilleur connu."""
    for var in [*model.x.values(), *model.z.values()]:
        model.m.add_hint(var, solver.value(var))
    model.m.minimize(goal)
    better = _solver(limit)
    found = better.solve(model.m) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    model.m.clear_hints()
    return better if found else solver


def _first_places(model: _Fixed, solver, limit: float):
    """Mêmes sports, mais chaque cours va dans le premier lieu de la liste qui est libre."""
    trial = model.m.clone()
    for var in model.x.values():
        trial.add(var == solver.value(var))
    trial.minimize(model.far())
    better = _solver(limit, 1)
    return better if better.solve(trial) in (cp_model.OPTIMAL, cp_model.FEASIBLE) else solver


def solve_fixed(ws: Workspace, issues: list[Issue]) -> SolveResult:
    model = _Fixed(ws)
    issues = issues + model.issues
    if any(i.severity == "error" for i in issues):
        return SolveResult(status="infeasible", issues=issues)

    cfg = ws.settings
    missing, *costs = model.costs()
    # d'abord un lieu pour chaque cours : cherché seul, c'est immédiat. « Impossible » n'est dit que si c'est prouvé
    model.m.minimize(missing)
    solver = _solver(cfg.time_limit)
    if solver.solve(model.m) != cp_model.OPTIMAL:
        return SolveResult(status="infeasible", issues=issues + [issue("too_long", target_type="place")])
    blocked = _blocked(model, solver)
    if blocked:
        culprit = _culprit(ws)
        rescued = None if culprit else _rescue(ws)
        if not rescued:
            return SolveResult(status="infeasible", issues=(culprit or _ways(ws, model, solver)) + blocked + issues)
        model, solver = rescued
        missing, *costs = model.costs()
    model.m.add(missing == 0)

    # poids : une règle ne cède jamais au profit d'une règle moins importante
    weights = [10**12, 10**9, 10**6, 10**3, 1]
    solver = _improve(model, solver, sum(w * c for w, c in zip(weights, costs, strict=True)), cfg.time_limit)
    best = [solver.value(c) for c in costs]
    for cost, value in zip(costs, best, strict=True):
        model.m.add(cost <= value)
    if model.alone:  # à qualité égale, réunir le plus possible les classes en barrette
        solver = _improve(model, solver, sum(model.alone), cfg.time_limit / 4)
        model.m.add(sum(model.alone) <= sum(solver.value(v) for v in model.alone))
    # puis les lieux préférés : le premier de la liste de chaque sport dès qu'il est libre
    solver = _improve(model, solver, model.far(), cfg.time_limit / 4)
    far = solver.value(model.far())
    solutions = [model.extract(solver, 0)]
    # variantes de même qualité, volontairement différentes les unes des autres
    deadline, wanted = time.monotonic() + cfg.time_limit, cfg.max_solutions
    sports, everything = list(model.x.values()), [*model.x.values(), *model.z.values()]
    found = [solver]
    # d'abord des plannings vraiment différents (un sport sur dix), puis à un sport près, puis à un lieu près
    gaps = [(sports, max(1, len({k[:3] for k in model.x}) // 10)), (sports, 1), (everything, 1)]
    while gaps and len(solutions) < wanted and time.monotonic() < deadline:
        variables, gap = gaps[0]
        other = model.m.clone()
        other.clear_objective()
        other.add(model.far() <= far + (max(3, far // 4) if variables is sports else 0))
        for old in found:
            chosen = [v for v in variables if old.value(v)]
            other.add(sum(chosen) <= len(chosen) - gap)
        solver = _solver(min(cfg.time_limit / 4, deadline - time.monotonic()), len(solutions))
        if solver.solve(other) in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            if variables is sports:
                solver = _first_places(model, solver, cfg.time_limit / 10)
            found.append(solver)
            solutions.append(model.extract(solver, len(solutions)))
        else:
            gaps.pop(0)

    broken = sum(found[0].value(v) for v in [*model.again, *model.winter.values(), *model.other.values()])
    if broken:
        issues = issues + [issue("relaxed", severity="warning", count=broken)]
    return SolveResult(status="relaxed" if broken else "ok", solutions=solutions, totalFound=len(solutions),
                       truncated=len(solutions) >= wanted, issues=issues)

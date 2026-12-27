"""Construction de l'emploi du temps d'EPS par programmation par contraintes (OR-Tools CP-SAT).

Entrées : une grille vide (créneaux ouverts / fermés), des niveaux avec leur
rythme (cycle de 1 à 4 semaines, chaque semaine = liste de séances avec leur
durée), des sports et des lieux avec leurs disponibilités.

Modèle
------
* Une **séance** = (niveau, semaine du cycle, numéro). Elle occupe un
  « candidat » : une suite de créneaux contigus d'un même jour dont la durée
  totale est exactement celle de la séance. Le créneau est le même toute l'année.
* ``x[l, p, k, s]`` : le niveau ``l`` pratique le sport ``s`` pendant la période ``p`` à la séance ``k``
  (``k`` vaut toujours 0, sauf si le niveau a une activité différente par séance).
* ``u[q, c, p, pl]`` : nombre de classes de la séance ``q``, placée au candidat
  ``c``, qui vont dans le lieu ``pl`` pendant la période ``p``.

Deux séances ne se gênent que si elles peuvent tomber la même semaine réelle :
on déroule le cycle commun (PPCM des cycles, au plus 12 semaines).

Règles réglables (``Settings``) : hiver, sports prioritaires, répétition des
sports, séances le même jour, classes simultanées dans des lieux différents.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from math import lcm

from ortools.sat.python import cp_model

from .fixed import MAX_VARIANTS, solve_fixed
from .messages import issue, render
from .schemas import (
    MODE_PERIODS,
    PERIODS,
    Assignment,
    Cell,
    Issue,
    Level,
    Placement,
    Solution,
    SolveResult,
    Sport,
    Violation,
    Workspace,
)
from .teachers import allowed_teachers, assign_all
from .units import join, join_issues, split
from .validation import blocking, validate


def fmt_minutes(m: int) -> str:
    return f"{m // 60}h{m % 60:02d}" if m % 60 else f"{m // 60}h"


@dataclass
class Candidate:
    day: int
    row: int  # première ligne couverte
    span: int  # nombre de lignes couvertes
    slots: list[str]  # identifiants des cellules (pour les disponibilités des lieux)
    cells: set[tuple[int, int]] = field(default_factory=set)  # (jour, ligne) couverts


@dataclass
class Session:
    level: Level
    week: int
    index: int
    minutes: int
    candidates: list[Candidate]


def candidates(ws: Workspace, minutes: int) -> list[Candidate]:
    """Toutes les suites de cellules ouvertes contiguës d'un jour dont la durée vaut ``minutes``."""
    tt = ws.timetable
    out: list[Candidate] = []
    for d in range(len(tt.days)):  # type: ignore[union-attr]
        col = sorted((c for c in tt.cells if c.day == d), key=lambda c: c.row)  # type: ignore[union-attr]
        for i, first in enumerate(col):
            total, run = 0, []
            for c in col[i:]:
                if c.closed or (run and c.row != run[-1].row + run[-1].row_span):
                    break
                run.append(c)
                total += sum(tt.rows[r].minutes for r in range(c.row, c.row + c.row_span))  # type: ignore[union-attr]
                if total >= minutes:
                    break
            if run and total == minutes:
                cells = {(d, r) for c in run for r in range(c.row, c.row + c.row_span)}
                out.append(Candidate(d, first.row, sum(c.row_span for c in run), [c.slot_id for c in run], cells))
    return out


def _packed(ws: Workspace, by_length: dict[int, list[Candidate]]) -> dict[int, list[Candidate]]:
    """Ne garde que les horaires « tassés » : ceux qui commencent quand une plage ou un lieu s'ouvre, ou juste après
    une autre séance. Tout planning peut s'y ramener en avançant ses séances : on ne perd aucune solution, et le
    calcul est bien plus court. (Remplissage par le bas : la même chose à l'envers, avec les fins.)"""
    tt = ws.timetable
    late = ws.preferences.fill_vertical == "bottom"

    def edge(c) -> tuple[int, int]:
        """Bord d'où l'on pousse : début (ou fin) de la cellule ou de la séance."""
        return c.day, c.row + (c.row_span if isinstance(c, Cell) else c.span) * late

    def far(c: Candidate) -> tuple[int, int]:
        return c.day, c.row + c.span * (not late)

    cells = {edge(c): c for c in tt.cells if not c.closed}  # type: ignore[union-attr]
    follows = {(c.day, c.row + c.row_span * (not late)): c for c in cells.values()}

    def opens(key: tuple[int, int], c: Cell) -> bool:
        before = follows.get(key)
        return before is None or any(set(p.availability.get(c.slot_id, [])) - set(p.availability.get(before.slot_id, []))
                                     for p in ws.places)

    todo = [key for key, c in cells.items() if opens(key, c)]
    starts = set(todo)
    from_edge: dict[tuple[int, int], list[Candidate]] = {}
    for found in by_length.values():
        for c in found:
            from_edge.setdefault(edge(c), []).append(c)
    while todo:
        for c in from_edge.get(todo.pop(), []):
            if far(c) not in starts:
                starts.add(far(c))
                todo.append(far(c))
    return {length: [c for c in found if edge(c) in starts] for length, found in by_length.items()}


def sessions(ws: Workspace) -> list[Session]:
    lengths = {minutes for lv in ws.levels for week in lv.cycle for minutes in week}
    cache = _packed(ws, {minutes: candidates(ws, minutes) for minutes in lengths})
    out = []
    for lv in ws.levels:
        for w, week in enumerate(lv.cycle):
            for k, minutes in enumerate(week):
                out.append(Session(lv, w, k, minutes, cache[minutes]))
    return out


def _available(ws: Workspace, lv: Level, sp: Sport, cand: Candidate, period: str) -> bool:
    """Un lieu du sport est-il libre (et encadré, si des professeurs sont saisis) sur tout ce créneau ?"""
    need = lv.groups if sp.barrette else 1
    return any(all(seg in pl.availability.get(sid, []) for sid in cand.slots for seg in PERIODS[period])
               and (not ws.teachers or len(allowed_teachers(ws, sp, pl, cand.day)) >= need)
               for pl in ws.places if pl.id in sp.place_ids)


def fill_cost(ws: Workspace, cand: Candidate) -> int:
    """Coût d'un candidat selon le sens de remplissage préféré : le jour compte avant l'heure."""
    pref = ws.preferences
    rows, days = len(ws.timetable.rows), len(ws.timetable.days)  # type: ignore[union-attr]
    h = {"left": cand.day, "right": days - 1 - cand.day, "none": 0}[pref.fill_horizontal]
    v = {"top": cand.row, "bottom": rows - (cand.row + cand.span), "none": 0}[pref.fill_vertical]
    return h * rows + v


def activity(lv: Level, index: int) -> int:
    """Numéro d'activité d'une séance : une par séance si le niveau le demande, sinon la même pour toutes."""
    return index if lv.per_session else 0


def activity_count(lv: Level) -> int:
    """Nombre d'activités différentes par période."""
    return max(1, *(len(week) for week in lv.cycle)) if lv.per_session else 1


def possible_in(ws: Workspace, lv: Level, sp: Sport, mine: list[Session], period: str) -> bool:
    """Le sport tient-il dans cette période ? (à toutes les séances, ou à au moins une si elles diffèrent)"""
    some = any if lv.per_session else all
    return some(any(_available(ws, lv, sp, c, period) for c in q.candidates) for q in mine)


def usable(ws: Workspace, lv: Level, sp, mine: list[Session]) -> bool:
    """Le sport peut-il être pratiqué par ce niveau à au moins une période ? Sinon l'algorithme l'ignore
    (il reste signalé par un avertissement) pour ne pas bloquer la répétition des autres sports."""
    cfg = ws.settings
    if sp.barrette and lv.groups < cfg.barrette_min_groups:
        return False
    caps = {p.id: p.capacity for p in ws.places}
    known = [pid for pid in sp.place_ids if pid in caps]
    if sp.barrette and max((caps[pid] for pid in known), default=0) < lv.groups:
        return False  # aucun lieu ne peut accueillir toutes les classes ensemble
    if not sp.barrette and lv.groups > 1 and cfg.separate_places_rule == "hard" and len(known) < lv.groups:
        return False
    return any(possible_in(ws, lv, sp, mine, p) for p in MODE_PERIODS[lv.mode])


def room_for(ws: Workspace, lv: Level, sp: Sport, mine: list[Session]) -> int:
    """Nombre maximal de classes de ce niveau qui peuvent faire ce sport dans l'année (borne haute)."""
    shortest = min((q for q in mine if q.minutes), key=lambda q: q.minutes)
    total = 0
    for pl in ws.places:
        if pl.id not in sp.place_ids:
            continue
        for period in MODE_PERIODS[lv.mode]:
            free = {c.day: -1 for c in shortest.candidates}  # jour -> dernière ligne prise
            for c in shortest.candidates:  # triés par heure : on enchaîne les séances sans chevauchement
                if c.row <= free[c.day] or not all(seg in pl.availability.get(sid, []) for sid in c.slots
                                                   for seg in PERIODS[period]):
                    continue
                free[c.day] = c.row + c.span - 1
                total += min(pl.capacity, len(allowed_teachers(ws, sp, pl, c.day)) if ws.teachers else pl.capacity)
    return total * len(lv.cycle)


def _crowded(ws: Workspace, all_sessions: list[Session]) -> list[Issue]:
    """Sports que toutes les classes d'un niveau doivent faire alors que leurs lieux n'ont pas assez de créneaux."""
    cfg = ws.settings
    sports = {s.id: s for s in ws.sports}
    out = []
    for lv in distinct(ws):
        mine = [q for q in all_sessions if q.level.id == lv.id]
        useful = [sports[s] for s in dict.fromkeys(lv.sport_ids) if s in sports and usable(ws, lv, sports[s], mine)]
        everyone = len(useful) <= len(MODE_PERIODS[lv.mode]) * activity_count(lv)
        classes = sum(x.groups for x in ws.levels if x.name == lv.name)
        for sp in useful:
            room = room_for(ws, lv, sp, mine)
            if (everyone or (sp.priority and cfg.priority_required)) and room < classes:
                out.append(issue("sport_too_small", target=sp.id, target_type="sport", sport=sp.name, level=lv.name,
                                 count=room, need=classes))
    return out


def distinct(ws: Workspace) -> list[Level]:
    """Un seul exemplaire des unités identiques (classes d'un même niveau) : le verdict est le même pour toutes."""
    return list({lv.model_dump_json(exclude={"id"}): lv for lv in reversed(ws.levels)}.values())[::-1]


def diagnose(ws: Workspace) -> list[Issue]:
    """Causes évidentes d'impossibilité, niveau par niveau."""
    cfg = ws.settings
    issues: list[Issue] = []
    sports = {s.id: s for s in ws.sports}
    all_sessions = sessions(ws)
    for lv in distinct(ws):
        mine = [q for q in all_sessions if q.level.id == lv.id]
        periods = MODE_PERIODS[lv.mode]
        needed = len(periods) * activity_count(lv)
        for q in mine:
            if not q.candidates:
                issues.append(issue("duration_impossible", target=lv.id, target_type="level",
                                    level=lv.name, duration=fmt_minutes(q.minutes)))
        if not cfg.same_day_allowed:
            for w, week in enumerate(lv.cycle):
                if len(week) > len(ws.timetable.days):  # type: ignore[union-attr]
                    issues.append(issue("too_many_sessions", target=lv.id, target_type="level", level=lv.name,
                                        count=len(week), days=len(ws.timetable.days)))  # type: ignore[union-attr]
        lsports = [sports[s] for s in dict.fromkeys(lv.sport_ids) if s in sports]
        prio = [s for s in lsports if s.priority]
        if cfg.priority_required and len(prio) > needed:
            issues.append(issue("too_many_priority", target=lv.id, target_type="level",
                                level=lv.name, count=len(prio), periods=needed))
        if not cfg.allow_repeat and len(lsports) < needed:
            issues.append(issue("not_enough_sports", target=lv.id, target_type="level",
                                level=lv.name, count=len(lsports), periods=needed))
        if any(not q.candidates for q in mine):
            continue
        usable: set[str] = set()
        playable = 0
        for sp in lsports:
            if sp.barrette and lv.groups < cfg.barrette_min_groups:
                issues.append(issue("barrette_single", severity="warning", target=sp.id, target_type="sport",
                                    sport=sp.name, level=lv.name, min=cfg.barrette_min_groups, count=lv.groups))
                continue
            caps = [p.capacity for p in ws.places if p.id in sp.place_ids]
            if sp.barrette and max(caps, default=0) < lv.groups:
                issues.append(issue("barrette_capacity", severity="warning", target=sp.id, target_type="sport",
                                    sport=sp.name, level=lv.name, count=lv.groups))
                continue
            if (not sp.barrette and lv.groups > 1 and cfg.separate_places_rule == "hard"
                    and len([pid for pid in sp.place_ids if pid in {p.id for p in ws.places}]) < lv.groups):
                issues.append(issue("separate_impossible", severity="warning", target=sp.id, target_type="sport",
                                    sport=sp.name, level=lv.name, count=lv.groups))
                continue
            possible = [p for p in periods if possible_in(ws, lv, sp, mine, p)]
            usable.update(possible)
            playable += bool(possible)
            if sp.priority and cfg.priority_required and not possible:
                issues.append(issue("priority_impossible", target=sp.id, target_type="sport",
                                    sport=sp.name, level=lv.name))
            for p in periods:
                if p not in possible:
                    issues.append(issue("sport_period_unavailable", severity="warning", target=sp.id,
                                        target_type="sport", sport=sp.name, level=lv.name, period=p))
        if playable > needed:
            issues.append(issue("sports_left", severity="warning", target=lv.id, target_type="level",
                                level=lv.name, count=playable, periods=needed))
        if len(usable) < len(periods):
            issues.append(issue("level_blocked", target=lv.id, target_type="level",
                                level=lv.name, count=len(periods) - len(usable)))
    return issues if blocking(issues) else issues + _crowded(ws, all_sessions)


class _Model:
    def __init__(self, ws: Workspace, soft_capacity: bool = False):
        self.ws = ws
        cfg = ws.settings
        m = self.m = cp_model.CpModel()
        sports = {s.id: s for s in ws.sports}
        places = self.places = {p.id: p for p in ws.places}
        winter = set(cfg.winter_segments)
        self.sessions = sessions(ws)
        self.weeks = lcm(*(len(lv.cycle) for lv in ws.levels))
        self.x: dict[tuple[str, str, int, str], cp_model.IntVar] = {}
        self.y: dict[tuple[int, int], cp_model.IntVar] = {}  # (séance, candidat) choisi
        self.u: dict[tuple[int, int, str, str], cp_model.IntVar] = {}  # (séance, candidat, période, lieu)
        self.v: dict[tuple[str, str], cp_model.IntVar] = {}  # hiver, par (niveau, période)
        self.sep: list = []  # classes simultanées dans un même lieu
        self.prio_used: list = []

        for lv in ws.levels:
            periods = MODE_PERIODS[lv.mode]
            own = [q for q in self.sessions if q.level.id == lv.id]
            lsports = [s for s in dict.fromkeys(lv.sport_ids) if s in sports and usable(ws, lv, sports[s], own)]
            acts = range(activity_count(lv))
            for p in periods:
                for k in acts:
                    for s in lsports:
                        self.x[lv.id, p, k, s] = m.new_bool_var(f"x_{lv.id}_{p}_{k}_{s}")
                    m.add_exactly_one(self.x[lv.id, p, k, s] for s in lsports)
                if len(lsports) >= len(acts):  # jamais deux fois le même sport dans la même semaine
                    for s in lsports:
                        m.add_at_most_one(self.x[lv.id, p, k, s] for k in acts)
            for s in lsports:
                used = sum(self.x[lv.id, p, k, s] for p in periods for k in acts)
                if len(lsports) < len(periods) * len(acts) and cfg.allow_repeat:
                    m.add(used >= 1)
                else:
                    m.add(used <= 1)
                    if sports[s].priority:
                        if cfg.priority_required:
                            m.add(used == 1)
                        else:
                            self.prio_used.append(used)

            mine = [(qi, q) for qi, q in enumerate(self.sessions) if q.level.id == lv.id]
            for qi, q in mine:
                ys = [m.new_bool_var(f"y_{qi}_{ci}") for ci in range(len(q.candidates))]
                for ci, var in enumerate(ys):
                    self.y[qi, ci] = var
                m.add_exactly_one(ys)
            # séances d'une même semaine : pas de chevauchement, jours différents si demandé
            for w in range(len(lv.cycle)):
                week = [(qi, q) for qi, q in mine if q.week == w]
                by_cell: dict[tuple[int, int], list] = {}
                by_day: dict[int, list] = {}
                for qi, q in week:
                    for ci, cand in enumerate(q.candidates):
                        by_day.setdefault(cand.day, []).append(self.y[qi, ci])
                        for cell in cand.cells:
                            by_cell.setdefault(cell, []).append(self.y[qi, ci])
                for group in (by_cell.values() if cfg.same_day_allowed else by_day.values()):
                    m.add_at_most_one(group)
                # symétrie : deux séances de même durée sont interchangeables
                for (qa, a), (qb, b) in ((p1, p2) for i, p1 in enumerate(week) for p2 in week[i + 1:]):
                    if a.minutes == b.minutes and not lv.per_session:
                        m.add(sum(ci * self.y[qa, ci] for ci in range(len(a.candidates)))
                              < sum(ci * self.y[qb, ci] for ci in range(len(b.candidates))))

            barrette = {(p, k): [self.x[lv.id, p, k, s] for s in lsports if sports[s].barrette]
                        for p in periods for k in acts}
            for p in periods:
                segs = PERIODS[p]
                is_winter = cfg.winter_rule != "off" and bool(winter.intersection(segs))
                outdoor_uses = []
                for qi, q in mine:
                    k = activity(lv, q.index)
                    paired = barrette[p, k]
                    for ci, cand in enumerate(q.candidates):
                        cand_places = []
                        for pid, place in places.items():
                            supporting = [self.x[lv.id, p, k, s] for s in lsports if pid in sports[s].place_ids]
                            if not supporting:
                                continue
                            if not all(seg in place.availability.get(sid, []) for sid in cand.slots for seg in segs):
                                continue
                            if place.outdoor and is_winter and cfg.winter_rule == "hard":
                                continue
                            n = m.new_int_var(0, lv.groups, f"u_{qi}_{ci}_{p}_{pid}")
                            m.add(n <= lv.groups * sum(supporting))
                            self.u[qi, ci, p, pid] = n
                            cand_places.append(pid)
                            if place.outdoor and is_winter:
                                used = m.new_bool_var("")
                                m.add(n <= lv.groups * used)
                                outdoor_uses.append(used)
                            if lv.groups > 1:
                                # hors barrette, une classe par lieu (ou écart compté si règle souple)
                                limit = [lv.groups * b for b in paired]
                                if cfg.separate_places_rule == "hard":
                                    m.add(n <= 1 + sum(limit))
                                elif cfg.separate_places_rule == "soft":
                                    shared = m.new_bool_var("")
                                    m.add(n <= 1 + sum(limit) + lv.groups * shared)
                                    self.sep.append(shared)
                        m.add(sum(self.u[qi, ci, p, pid] for pid in cand_places) == lv.groups * self.y[qi, ci])
                        # barrette : toutes les classes dans un seul lieu
                        if paired and lv.groups > 1 and cand_places:
                            flags = []
                            for pid in cand_places:
                                f = m.new_bool_var("")
                                m.add(self.u[qi, ci, p, pid] <= lv.groups * f)
                                flags.append(f)
                            m.add(sum(flags) <= 1 + len(flags) * (1 - sum(paired)))
                if outdoor_uses:
                    v = m.new_bool_var(f"v_{lv.id}_{p}")
                    for used in outdoor_uses:
                        m.add(v >= used)
                    self.v[lv.id, p] = v

        self._interchangeable()

        # capacité des lieux : par semaine réelle du cycle commun, cellule et segment de l'année
        self.load: dict[tuple, list] = {}
        for (qi, ci, p, pid), n in self.u.items():
            q = self.sessions[qi]
            cycle = len(q.level.cycle)
            for real in range(q.week, self.weeks, cycle):
                for cell in q.candidates[ci].cells:
                    for seg in PERIODS[p]:
                        self.load.setdefault((pid, real, cell, seg), []).append((n, q.level.name))
        if ws.teachers:
            self._teachers()
        # en mode diagnostic, la capacité peut être dépassée (dépassement minimisé)
        self.overflow: dict[tuple, cp_model.IntVar] = {}
        for key, terms in self.load.items():
            cap = places[key[0]].capacity
            if soft_capacity:
                self.overflow[key] = m.new_int_var(0, sum(q.level.groups for q in self.sessions), "")
                m.add(sum(n for n, _ in terms) <= cap + self.overflow[key])
            else:
                m.add(sum(n for n, _ in terms) <= cap)

        self.winter_count = sum(self.v.values())
        self.sep_count = sum(self.sep)
        self.prio_count = sum(self.prio_used)
        self.fill = sum(fill_cost(ws, self.sessions[qi].candidates[ci]) * var for (qi, ci), var in self.y.items())

    def _interchangeable(self) -> None:
        """Classes d'un même niveau : on les range par horaire, sinon le solveur essaie toutes les permutations."""
        first: dict[str, int] = {}
        for qi, q in enumerate(self.sessions):
            first.setdefault(q.level.id, qi)
        last: dict[str, int] = {}
        for lv in self.ws.levels:
            qi, kind = first[lv.id], lv.model_dump_json(exclude={"id"})
            if kind in last:
                before = last[kind]
                span = range(len(self.sessions[qi].candidates))
                self.m.add(sum(ci * self.y[before, ci] for ci in span) <= sum(ci * self.y[qi, ci] for ci in span))
            last[kind] = qi

    def _teachers(self) -> None:
        """À tout moment, chaque classe doit pouvoir avoir son professeur. ``needs`` : classes à encadrer et qui peut
        le faire ; pour tout groupe de professeurs, les classes qui ne dépendent que d'eux ne sont jamais plus
        nombreuses qu'eux (théorème de Hall)."""
        ws, m = self.ws, self.m
        sports = {s.id: s for s in ws.sports}
        rights: dict[tuple[str, str, int], frozenset[str]] = {}
        needs: dict[tuple, list] = {}
        for (qi, ci, p, pid), n in self.u.items():
            q = self.sessions[qi]
            cand, k = q.candidates[ci], activity(q.level, q.index)
            by_right: dict[frozenset[str], list] = {}
            for sid in dict.fromkeys(q.level.sport_ids):
                x = self.x.get((q.level.id, p, k, sid))
                if x is None or pid not in sports[sid].place_ids:
                    continue
                key = (sid, pid, cand.day)
                if key not in rights:
                    rights[key] = allowed_teachers(ws, sports[sid], self.places[pid], cand.day)
                by_right.setdefault(rights[key], []).append(x)
            for who, xs in by_right.items():
                part = n
                if len(by_right) > 1:  # les professeurs possibles dépendent du sport choisi
                    part = m.new_int_var(0, q.level.groups, "")
                    m.add(part >= n - q.level.groups * (1 - sum(xs)))
                for real in range(q.week, self.weeks, len(q.level.cycle)):
                    for cell in cand.cells:
                        for seg in PERIODS[p]:
                            needs.setdefault((real, cell, seg), []).append((who, part, q.level.groups))
        done: set[tuple] = set()
        for terms in needs.values():
            family = {who for who, _, _ in terms}
            for who in list(family):  # réunions deux à deux, et tout le monde
                family |= {who | other for other in list(family)} if len(family) < 32 else set()
            family.add(frozenset(t.id for t in ws.teachers))
            for group in family:
                mine = [(part, size) for who, part, size in terms if who <= group]
                sig = (len(group), *sorted({part.index for part, _ in mine}))
                if sum(size for _, size in mine) > len(group) and sig not in done:
                    done.add(sig)
                    m.add(sum(part for part, _ in mine) <= len(group))

    def owned(self) -> list[tuple[str, cp_model.IntVar]]:
        """(niveau, variable de choix) : sports, horaires et lieux."""
        return ([(key[0], v) for key, v in self.x.items()]
                + [(self.sessions[key[0]].level.id, v) for d in (self.y, self.u) for key, v in d.items()])

    def extract(self, solver, index: int) -> Solution:
        plan: dict[str, dict[str, list[str]]] = {}
        for (lid, p, _, s), var in self.x.items():  # séances dans l'ordre
            if solver.value(var):
                plan.setdefault(lid, {}).setdefault(p, []).append(s)
        assignments = []
        for qi, q in enumerate(self.sessions):
            ci = next(ci for ci in range(len(q.candidates)) if solver.value(self.y[qi, ci]))
            cand = q.candidates[ci]
            for p in MODE_PERIODS[q.level.mode]:
                pls = [Placement(placeId=pid, groups=solver.value(n)) for (a, b, pp, pid), n in self.u.items()
                       if a == qi and b == ci and pp == p and solver.value(n) > 0]
                assignments.append(Assignment(slotId=cand.slots[0], levelId=q.level.id, session=q.index, week=q.week,
                                              day=cand.day, row=cand.row, span=cand.span, minutes=q.minutes,
                                              period=p, sportId=plan[q.level.id][p][activity(q.level, q.index)], placements=pls))
        violations = []
        names = {lv.id: lv.name for lv in self.ws.levels}
        for (lid, p), v in self.v.items():
            if solver.value(v):
                pids = sorted({a.placements[i].place_id for a in assignments if a.level_id == lid and a.period == p
                               for i in range(len(a.placements)) if self.places[a.placements[i].place_id].outdoor})
                params = {"level": names[lid], "place": ", ".join(self.places[x].name for x in pids), "period": p}
                violations.append(Violation(rule="winter_outdoor", levelId=lid, period=p, placeId=pids[0],
                                            params=params, message=render("winter_outdoor", params)))
        for a in assignments if self.ws.settings.separate_places_rule == "soft" else []:
            for pl in a.placements:
                if pl.groups > 1 and not any(s.barrette for s in self.ws.sports if s.id == a.sport_id):
                    params = {"level": names[a.level_id], "place": self.places[pl.place_id].name, "period": a.period}
                    violations.append(Violation(rule="same_place", levelId=a.level_id, period=a.period,
                                                placeId=pl.place_id, params=params,
                                                message=render("same_place", params)))
        cost = sum(fill_cost(self.ws, self.sessions[qi].candidates[ci]) for (qi, ci), var in self.y.items()
                   if solver.value(var))
        return Solution(index=index, plan=plan, weeks=self.weeks, fillCost=cost, assignments=assignments,
                        violations=violations)


def _run(m: cp_model.CpModel, limit: float, seed: int = 0, gap: float = 0.0) -> cp_model.CpSolver | None:
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.1, limit)
    solver.parameters.random_seed = seed
    solver.parameters.relative_gap_limit = gap
    return solver if solver.solve(m) in (cp_model.OPTIMAL, cp_model.FEASIBLE) else None


def _hint(model: _Model, solver: cp_model.CpSolver) -> None:
    """Repart du dernier planning trouvé."""
    model.m.clear_hints()
    for var in [*model.x.values(), *model.y.values(), *model.u.values()]:
        model.m.add_hint(var, solver.value(var))


def _optimum(ws: Workspace) -> tuple[_Model, cp_model.CpSolver, int, int] | None:
    """Optimum lexicographique : écarts d'hiver, lieux partagés, sports prioritaires placés, puis sens de remplissage."""
    model = _Model(ws)
    big = len(model.prio_used) + 1
    bigger = big * (len(model.sep) + 1)
    model.m.minimize(model.winter_count * bigger + model.sep_count * big - model.prio_count)
    solver = _run(model.m, ws.settings.time_limit)
    if solver is None:
        return None
    winter, sep = int(solver.value(model.winter_count)), int(solver.value(model.sep_count))
    for count in (model.winter_count, model.sep_count, model.prio_count):
        model.m.add(count == int(solver.value(count)))
    return model, solver, winter, sep


def _variants(model: _Model, solver: cp_model.CpSolver) -> tuple[list[Solution], bool]:
    """Le meilleur planning, puis d'autres de même qualité, volontairement différents les uns des autres."""
    ws, m = model.ws, model.m
    limit = ws.settings.time_limit
    _hint(model, solver)
    m.minimize(model.fill)
    solver = _run(m, limit / 2, gap=0.0 if len(ws.levels) <= 4 else 0.02) or solver  # sans mieux, on garde le premier planning
    solutions = [model.extract(solver, 0)]
    seen = {_key(solutions[0])}
    # autour du meilleur remplissage : chaque séance peut s'en écarter d'environ un jour
    m.add(model.fill <= int(solver.value(model.fill)) + len(model.sessions) * len(ws.timetable.rows))  # type: ignore[union-attr]
    wanted = min(ws.settings.max_solutions, MAX_VARIANTS)
    rng = random.Random(1)
    deadline, repeats = time.monotonic() + limit / 2, 0
    while len(solutions) < wanted and repeats < 5 and time.monotonic() < deadline:
        # on rebat les cartes de quelques niveaux ou groupes de classes à la fois : rapide même avec 20 classes
        free = set(rng.sample([lv.id for lv in ws.levels], min(4, len(ws.levels))))
        _hint(model, solver)
        trial = m.clone()
        trial.minimize(sum(rng.randint(0, 20) * v for v in [*model.x.values(), *model.y.values()]))
        for owner, var in model.owned():
            if owner not in free:
                trial.add(var == solver.value(var))
        found = _run(trial, min(2.0, deadline - time.monotonic()), len(solutions))
        sol = model.extract(found, 0) if found else None
        if found is None or _key(sol) in seen:
            repeats += 1
            continue
        solver = found
        seen.add(_key(sol))
        solutions.append(sol)
    solutions.sort(key=lambda x: x.fill_cost)
    for i, sol in enumerate(solutions):
        sol.index = i
    return solutions, len(solutions) >= wanted


def _key(sol: Solution) -> tuple:
    return tuple(sorted((a.level_id, a.week, a.day, a.row, a.span, a.period, a.sport_id,
                         tuple(sorted((p.place_id, p.groups) for p in a.placements))) for a in sol.assignments))


def _possible(ws: Workspace, limit: float) -> bool | None:
    """Un planning existe-t-il ? None si le temps a manqué pour le savoir."""
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.5, limit)
    return {cp_model.OPTIMAL: True, cp_model.FEASIBLE: True, cp_model.INFEASIBLE: False}.get(
        solver.solve(_Model(ws).m))


def explain(ws: Workspace) -> list[Issue]:
    """Pourquoi aucun planning n'existe : niveau impossible seul, ou lieu surchargé (qui, où, quand)."""
    out: list[Issue] = []
    pause = ws.settings.time_limit / 10  # un diagnostic rapide : sans preuve, on ne conclut pas
    for lv in distinct(ws):
        alone = ws.model_copy(update={"levels": [lv], "teachers": []})
        if _possible(alone, pause) is False:
            out.append(issue("level_alone_impossible", target=lv.id, target_type="level", level=lv.name))
    if out:
        return out
    # possible sans les professeurs : ce sont eux qui manquent
    if ws.teachers and _possible(ws.model_copy(update={"teachers": []}), pause * 3):
        return [issue("not_enough_teachers", target_type="teacher", count=len(ws.teachers))]

    ws = ws.model_copy(update={"teachers": []})
    model = _Model(ws, soft_capacity=True)
    model.m.minimize(sum(model.overflow.values()))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = ws.settings.time_limit / 2
    solver.parameters.num_workers = 1  # diagnostic reproductible
    # chaque niveau est faisable seul et seule la capacité relie les niveaux : ce modèle n'échoue qu'en cas de
    # temps de calcul dépassé
    if solver.solve(model.m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):  # pragma: no cover
        return [issue("too_long", target_type="level")]
    tt = ws.timetable
    seg_fr = {"Q1": "sept–nov", "Q2": "déc–janv", "Q3": "févr–mars", "Q4": "avr–juin"}
    seen: dict[str, Issue] = {}
    for (pid, _, (day, row), seg), var in sorted(model.overflow.items(), key=lambda kv: (kv[0][2], kv[0][3])):
        if pid in seen or not solver.value(var):
            continue
        place = model.places[pid]
        levels = sorted({name for n, name in model.load[(pid, _, (day, row), seg)] if solver.value(n)})
        sports = sorted({s.name for s in ws.sports if pid in s.place_ids})
        seen[pid] = issue("place_overloaded", target=pid, target_type="place", place=place.name,
                          levels=", ".join(levels), day=tt.days[day], time=tt.rows[row].start,  # type: ignore[union-attr]
                          segment=seg_fr[seg], capacity=place.capacity, sports=", ".join(sports))
    # aucun lieu surchargé : un planning existe, c'est le temps de calcul qui a manqué
    return list(seen.values()) or [issue("too_long", target_type="level")]


def solve(ws: Workspace) -> SolveResult:
    issues = validate(ws)
    if blocking(issues):
        return SolveResult(status="infeasible", issues=issues)
    if ws.preferences.scheduling == "fixed":
        return solve_fixed(ws, issues)

    ws, units = split(ws)

    def failed(found: list[Issue]) -> SolveResult:
        return SolveResult(status="infeasible", issues=join_issues(units, issues + found))

    diag = diagnose(ws)
    if blocking(diag):
        return failed(diag)

    best = _optimum(ws)
    if best is None:
        return failed(diag + explain(ws))

    model, solver, winter, sep = best
    cfg = ws.settings
    limits = []
    # les limites se comptent par niveau : avec des classes nommées, les écarts sont seulement signalés
    if winter > cfg.max_winter_violations and not units:
        limits.append(issue("winter_limit", target_type="place", count=winter, max=cfg.max_winter_violations))
    if sep > cfg.max_separate_violations and not units:
        limits.append(issue("separate_limit", target_type="place", count=sep, max=cfg.max_separate_violations))
    if limits:
        return failed(limits)

    solutions, truncated = _variants(model, solver)
    assign_all(ws, solutions, cfg.time_limit / 4)
    staffed = [s for s in solutions if all(v.rule != "no_teacher" for v in s.violations)]
    solutions = staffed or solutions  # une variante où il manque un professeur ne sert que s'il n'y a pas mieux
    for i, sol in enumerate(solutions):
        sol.index = i
    join(units, solutions)
    issues = issues + diag  # avertissements : sports ignorés car impossibles, etc.
    if winter or sep:
        issues = issues + [issue("relaxed", severity="warning", count=winter + sep)]
    return SolveResult(status="relaxed" if winter or sep else "ok", solutions=solutions,
                       totalFound=len(solutions), truncated=truncated, issues=join_issues(units, issues))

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
* ``u[q, c, p, pl]`` : la séance ``q``, placée au candidat ``c``, a lieu dans ``pl`` pendant la période ``p``.

Chaque niveau est ici **une classe** (voir ``units.py``). Un lieu accueille une ou plusieurs classes à la fois selon
le sport et l'heure (voir ``capacity.py``).

Deux séances ne se gênent que si elles peuvent tomber la même semaine réelle :
on déroule le cycle commun (PPCM des cycles, au plus 12 semaines).

Règles réglables (``Settings``) : hiver, sports prioritaires, répétition des
sports, séances le même jour.
"""

from __future__ import annotations

import gc
import random
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from math import lcm

from ortools.sat.python import cp_model

from . import capacity
from .fixed import lateness, solve_fixed
from .messages import issue, render
from .schemas import (
    MODE_PERIODS,
    PERIODS,
    Assignment,
    Cell,
    Issue,
    Level,
    Place,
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

MANY = 10**6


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
                                     or capacity.at(p, c.slot_id) > capacity.at(p, before.slot_id) for p in ws.places)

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


def _free(ws: Workspace, sp: Sport, pl: Place, cand: Candidate, period: str) -> int:
    """Combien de classes peuvent faire ce sport dans ce lieu, sur tout ce créneau et toute cette période ? (selon le
    lieu, l'hiver et les professeurs, s'ils sont saisis)"""
    cfg, segs = ws.settings, PERIODS[period]
    if (pl.id not in sp.place_ids or not all(seg in pl.availability.get(sid, []) for sid in cand.slots for seg in segs)
            or (pl.outdoor and not sp.winter_ok and cfg.winter_rule == "hard" and set(segs) & set(cfg.winter_segments))):
        return 0
    room = capacity.least(pl, sp.id, cand.slots)
    if ws.teachers:
        room = min(room, len(allowed_teachers(ws, sp, pl, cand.day)))
    return room if room >= together(ws, sp) else 0


def together(ws: Workspace, sp: Sport) -> int:
    """Nombre minimal de classes ensemble pour ce sport (barrette)."""
    return ws.settings.barrette_min_groups if sp.barrette else 1


def class_count(ws: Workspace, lv: Level) -> int:
    return sum(x.name == lv.name for x in ws.levels)


def mates(ws: Workspace, lv: Level, sp: Sport) -> int:
    """Nombre de classes (celle-ci comprise) qui peuvent se réunir en barrette : le niveau, ou tous les niveaux au même
    rythme qui font ce sport si la barrette les mélange."""
    if not sp.barrette_mixed:
        return class_count(ws, lv)
    return sum(sp.id in x.sport_ids and x.mode == lv.mode and len(x.cycle) == len(lv.cycle) for x in ws.levels)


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
    return some(any(_free(ws, sp, pl, c, period) for c in q.candidates for pl in ws.places) for q in mine)


def usable(ws: Workspace, lv: Level, sp: Sport, mine: list[Session]) -> bool:
    """Le sport peut-il être pratiqué par ce niveau à au moins une période ? Sinon l'algorithme l'ignore
    (il reste signalé par un avertissement) pour ne pas bloquer la répétition des autres sports."""
    return (mates(ws, lv, sp) >= together(ws, sp)
            and any(possible_in(ws, lv, sp, mine, p) for p in MODE_PERIODS[lv.mode]))


def room_for(ws: Workspace, lv: Level, sp: Sport, mine: list[Session]) -> int:
    """Nombre maximal de classes de ce niveau qui peuvent faire ce sport dans l'année (borne haute)."""
    real = [q for q in mine if q.minutes]
    shortest = min(real, key=lambda q: q.minutes)
    cycle, slots = len(lv.cycle), capacity.slot_ids(ws)
    # même sport à toutes les séances : une classe en prend autant dans le cycle
    each = 1 if lv.per_session else len(real)
    total = 0
    for period in MODE_PERIODS[lv.mode]:
        starts = 0
        for pl in ws.places:
            load: dict[tuple[int, int], int] = {}
            for c in shortest.candidates:  # par heure de fin : on accepte tout ce qui tient encore
                if not _free(ws, sp, pl, c, period):
                    continue
                staff = len(allowed_teachers(ws, sp, pl, c.day)) if ws.teachers else MANY
                room = min(min(capacity.limit(pl, sp.id, slots[cell]), staff) - load.get(cell, 0) for cell in c.cells)
                if room > 0:
                    starts += room
                    load.update({cell: load.get(cell, 0) + room for cell in c.cells})
        total += starts * cycle // each
    if sp.barrette and not sp.barrette_mixed:  # des groupes de ``least`` à ``most`` classes : 3 classes ne tiennent pas dans un lieu qui en prend 2
        least = together(ws, sp)
        most = max(_free(ws, sp, pl, c, p) for p in MODE_PERIODS[lv.mode] for pl in ws.places for c in shortest.candidates)
        total = next(n for n in range(min(total, class_count(ws, lv)), -1, -1) if -(-n // most) * least <= n)
    return total


def _crowded(ws: Workspace, all_sessions: list[Session]) -> dict[str, list[tuple[Sport, int, bool]]]:
    """niveau -> sports que ses classes ne peuvent pas toutes faire, faute de créneaux dans leurs lieux :
    (sport, nombre de classes possible, bloquant ?). Bloquant si le sport est obligatoire ou la répétition interdite ;
    sinon, les classes en trop referont un autre de leurs sports."""
    cfg = ws.settings
    sports = {s.id: s for s in ws.sports}
    out: dict[str, list[tuple[Sport, int, bool]]] = {}
    for lv in distinct(ws):
        mine = [q for q in all_sessions if q.level.id == lv.id]
        useful = [sports[s] for s in dict.fromkeys(lv.sport_ids) if s in sports and usable(ws, lv, sports[s], mine)]
        everyone = len(useful) <= len(MODE_PERIODS[lv.mode]) * activity_count(lv)
        for sp in useful:
            forced = sp.priority and cfg.priority_required
            if (everyone or forced) and (room := room_for(ws, lv, sp, mine)) < class_count(ws, lv):
                out.setdefault(lv.name, []).append((sp, room, forced or not cfg.allow_repeat or len(useful) == 1))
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
            need = together(ws, sp)
            # seulement un avertissement, même pour un sport obligatoire : souvent, les classes ne sont pas encore saisies
            if mates(ws, lv, sp) < need:
                issues.append(issue("barrette_single", severity="warning", target=sp.id, target_type="sport",
                                    sport=sp.name, level=lv.name, min=need, count=mates(ws, lv, sp)))
                continue
            if max((capacity.limit(p, sp.id, c.slot_id) for p in ws.places if p.id in sp.place_ids
                    for c in ws.timetable.cells), default=need) < need:  # type: ignore[union-attr]
                issues.append(issue("barrette_capacity", severity="warning", target=sp.id, target_type="sport",
                                    sport=sp.name, level=lv.name, count=need))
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
    if blocking(issues):
        return issues
    for name, found in _crowded(ws, all_sessions).items():
        for sp, room, stop in found:
            count = sum(x.name == name for x in ws.levels)
            issues.append(issue("sport_too_small" if stop else "sport_shared", severity="error" if stop else "warning",
                                target=sp.id, target_type="sport", sport=sp.name, level=name, count=room, need=count))
    return issues


class _Model:
    def __init__(self, ws: Workspace, soft_capacity: bool = False):
        self.ws = ws
        cfg = ws.settings
        m = self.m = cp_model.CpModel()
        sports = self.sports = {s.id: s for s in ws.sports}
        places = self.places = {p.id: p for p in ws.places}
        winter = set(cfg.winter_segments)
        self.sessions = sessions(ws)
        self.weeks = lcm(*(len(lv.cycle) for lv in ws.levels))
        self.x: dict[tuple[str, str, int, str], cp_model.IntVar] = {}
        self.y: dict[tuple[int, int], cp_model.IntVar] = {}  # (séance, candidat) choisi
        self.u: dict[tuple[int, int, str, str], cp_model.IntVar] = {}  # (séance, candidat, période, lieu)
        self.v: dict[tuple[str, str], cp_model.IntVar] = {}  # hiver, par (niveau, période)
        self.prio_used: list = []
        self.again: list = []  # sports refaits par une classe, faute de place dans les lieux des autres
        self.cells = capacity.slot_ids(ws)
        self._pairs: dict[tuple, cp_model.IntVar] = {}
        crowded = _crowded(ws, self.sessions)
        done: dict[tuple[str, str], list] = {}  # (niveau, sport) -> classes qui le font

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
                must = sports[s].priority and cfg.priority_required
                if lv.name in crowded and cfg.allow_repeat:
                    again = m.new_int_var(0, len(periods) * len(acts), "")
                    m.add(again >= used - 1)
                    self.again.append(again)
                    once = m.new_bool_var("")
                    m.add(used >= once)
                    m.add(used <= len(periods) * len(acts) * once)
                    done.setdefault((lv.name, s), []).append(once)
                    if must:
                        m.add(once == 1)
                    elif sports[s].priority:
                        self.prio_used.append(once)
                elif len(lsports) < len(periods) * len(acts) and cfg.allow_repeat:
                    m.add(used >= 1)
                else:
                    m.add(used <= 1)
                    if sports[s].priority:
                        if must:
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

            for p in periods:
                segs = PERIODS[p]
                is_winter = cfg.winter_rule != "off" and bool(winter.intersection(segs))
                outdoor_uses = []
                for qi, q in mine:
                    k = activity(lv, q.index)
                    for ci, cand in enumerate(q.candidates):
                        chosen = []
                        for pid, place in places.items():
                            here = [s for s in lsports if pid in sports[s].place_ids]
                            cold = [s for s in here if place.outdoor and is_winter and not sports[s].winter_ok]
                            if cfg.winter_rule == "hard":  # dehors en hiver : seulement les sports qui le permettent
                                here = [s for s in here if s not in cold]
                            supporting = [self.x[lv.id, p, k, s] for s in here]
                            if not supporting:
                                continue
                            if not all(seg in place.availability.get(sid, []) for sid in cand.slots for seg in segs):
                                continue
                            n = self.u[qi, ci, p, pid] = m.new_bool_var(f"u_{qi}_{ci}_{p}_{pid}")
                            m.add(n <= sum(supporting))
                            chosen.append(n)
                            if cold and len(cold) < len(here):  # compte seulement si le sport choisi craint l'hiver
                                bad, chills = m.new_bool_var(""), sum(self.x[lv.id, p, k, s] for s in cold)
                                m.add(bad <= n)
                                m.add(bad <= chills)
                                m.add(bad >= n + chills - 1)
                                outdoor_uses.append(bad)
                            elif set(cold) & set(here):
                                outdoor_uses.append(n)
                        m.add(sum(chosen) == self.y[qi, ci])
                if outdoor_uses:
                    v = self.v[lv.id, p] = m.new_bool_var(f"v_{lv.id}_{p}")
                    m.add_max_equality(v, outdoor_uses)

        for name, found in crowded.items():  # borne connue d'avance : le solveur n'a pas à la redécouvrir
            for sp, room, _ in found:
                m.add(sum(done.get((name, sp.id), [])) <= room)
        self._together()
        self._interchangeable()

        # capacité des lieux : par semaine réelle du cycle commun, cellule et segment de l'année. Chaque classe prend
        # une part du lieu, plus grande si son sport y accueille moins de classes.
        self.load: dict[tuple, list] = {}  # -> [(variable, part, classe)]
        for (qi, ci, p, pid), n in self.u.items():
            q, place = self.sessions[qi], places[pid]
            for cell in q.candidates[ci].cells:
                slot = self.cells[cell]
                size, usual = capacity.whole(place, slot), capacity.at(place, slot)
                by_limit: dict[int, list[str]] = {}
                for s in place.sport_capacity:
                    if capacity.limit(place, s, slot) < usual:
                        by_limit.setdefault(capacity.limit(place, s, slot), []).append(s)
                parts = [(n, size // usual, qi)]
                parts += [(self._doing((qi, ci, p, pid), tuple(sids)), size // most - size // usual, qi)
                          for most, sids in by_limit.items() if self._chosen(qi, p, pid, sids)]
                for real in range(q.week, self.weeks, len(q.level.cycle)):
                    for seg in PERIODS[p]:
                        self.load.setdefault((pid, real, cell, seg), []).extend(parts)
        if ws.teachers:
            self._teachers()
        # en mode diagnostic, la capacité peut être dépassée (dépassement minimisé)
        self.overflow: dict[tuple, cp_model.IntVar] = {}
        seen: set[tuple] = set()
        for key, terms in self.load.items():
            size = capacity.whole(places[key[0]], self.cells[key[2]])
            if soft_capacity:
                self.overflow[key] = m.new_int_var(0, sum(part for _, part, _ in terms), "")
                m.add(sum(part * n for n, part, _ in terms) <= size + self.overflow[key])
            elif sum(part for _, part, _ in terms) > size and (sig := (size, *((n.index, k) for n, k, _ in terms))) not in seen:
                # des lignes voisines portent souvent les mêmes séances : une seule contrainte suffit
                seen.add(sig)
                m.add(sum(part * n for n, part, _ in terms) <= size)

        self.winter_count = sum(self.v.values())
        self.again_count = sum(self.again)
        self.prio_count = sum(self.prio_used)
        self.fill = sum(fill_cost(ws, self.sessions[qi].candidates[ci]) * var for (qi, ci), var in self.y.items())

    def _chosen(self, qi: int, p: str, pid: str, sids: Iterable[str]) -> list[cp_model.IntVar]:
        """Choix possibles de cette séance parmi ces sports, dans ce lieu."""
        q = self.sessions[qi]
        k = activity(q.level, q.index)
        return [self.x[q.level.id, p, k, s] for s in sids
                if (q.level.id, p, k, s) in self.x and pid in self.sports[s].place_ids]

    def _doing(self, key: tuple[int, int, str, str], sids: tuple[str, ...]) -> cp_model.IntVar:
        """Vrai si cette séance a lieu là **et** avec un de ces sports."""
        if (key, sids) not in self._pairs:
            qi, _, p, pid = key
            both = self._pairs[key, sids] = self.m.new_bool_var("")
            picked = sum(self._chosen(qi, p, pid, sids))
            self.m.add(both <= self.u[key])
            self.m.add(both <= picked)
            self.m.add(both >= self.u[key] + picked - 1)
        return self._pairs[key, sids]

    def _together(self) -> None:
        """Barrette : une classe n'y va jamais seule. Assez d'autres classes de son niveau (ou de tout niveau, si
        la barrette les mélange) y font le même sport, dans le même lieu et à la même heure."""
        groups: dict[tuple, list[tuple]] = {}
        for qi, ci, p, pid in self.u:
            q = self.sessions[qi]
            for sp in self.ws.sports:
                if sp.barrette and self._chosen(qi, p, pid, [sp.id]):
                    who = ("", len(q.level.cycle)) if sp.barrette_mixed else (q.level.name, 0)
                    groups.setdefault((who, q.week, q.minutes, ci, p, pid, sp.id), []).append((qi, ci, p, pid))
        for (*_, sid), keys in groups.items():
            # une classe n'a jamais deux séances au même moment : chaque terme est une classe
            there = [self._doing(key, (sid,)) for key in keys]
            count = self.m.new_int_var(0, len(there), "")
            self.m.add(count == sum(there))
            for one in there:
                self.m.add(count >= together(self.ws, self.sports[sid]) * one)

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
        rights: dict[tuple[str, str, int], frozenset[str]] = {}
        needs: dict[tuple, list] = {}
        for (qi, ci, p, pid), n in self.u.items():
            q = self.sessions[qi]
            cand = q.candidates[ci]
            by_right: dict[frozenset[str], list[str]] = {}
            for sid in dict.fromkeys(q.level.sport_ids):
                if not self._chosen(qi, p, pid, [sid]):
                    continue
                key = (sid, pid, cand.day)
                if key not in rights:
                    rights[key] = allowed_teachers(ws, self.sports[sid], self.places[pid], cand.day)
                by_right.setdefault(rights[key], []).append(sid)
            for who, sids in by_right.items():
                # les professeurs possibles dépendent du sport choisi
                part = n if len(by_right) == 1 else self._doing((qi, ci, p, pid), tuple(sids))
                for real in range(q.week, self.weeks, len(q.level.cycle)):
                    for cell in cand.cells:
                        for seg in PERIODS[p]:
                            needs.setdefault((real, cell, seg), []).append((who, part))
        done: set[tuple] = set()
        for terms in needs.values():
            family = {who for who, _ in terms}
            for who in list(family):  # réunions deux à deux, et tout le monde
                family |= {who | other for other in list(family)} if len(family) < 32 else set()
            family.add(frozenset(t.id for t in ws.teachers))
            for group in family:
                mine = [part for who, part in terms if who <= group]
                sig = (len(group), *sorted(part.index for part in mine))
                if len(mine) > len(group) and sig not in done:
                    done.add(sig)
                    m.add(sum(mine) <= len(group))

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
                pls = [Placement(placeId=pid) for pid in self.places
                       if (qi, ci, p, pid) in self.u and solver.value(self.u[qi, ci, p, pid])]
                assignments.append(Assignment(slotId=cand.slots[0], levelId=q.level.id, session=q.index, week=q.week,
                                              day=cand.day, row=cand.row, span=cand.span, minutes=q.minutes,
                                              period=p, sportId=plan[q.level.id][p][activity(q.level, q.index)], placements=pls))
        violations = []
        names = {lv.id: lv.name for lv in self.ws.levels}
        for (lid, p), v in self.v.items():
            if solver.value(v):
                pids = sorted({a.placements[i].place_id for a in assignments if a.level_id == lid and a.period == p
                               for i in range(len(a.placements)) if self.places[a.placements[i].place_id].outdoor and not self.sports[a.sport_id].winter_ok})
                params = {"level": names[lid], "place": ", ".join(self.places[x].name for x in pids), "period": p}
                violations.append(Violation(rule="winter_outdoor", levelId=lid, period=p, placeId=pids[0],
                                            params=params, message=render("winter_outdoor", params)))
        if any(solver.value(v) for v in self.again):
            violations += self._repeats(plan)
        cost = sum(fill_cost(self.ws, self.sessions[qi].candidates[ci]) for (qi, ci), var in self.y.items()
                   if solver.value(var))
        return Solution(index=index, plan=plan, weeks=self.weeks, fillCost=cost, assignments=assignments,
                        violations=violations)


    def _repeats(self, plan: dict[str, dict[str, list[str]]]) -> list[Violation]:
        """Classes qui refont un sport alors que leur niveau en a assez pour toute l'année."""
        out = []
        for lv in self.ws.levels:
            chosen = [s for sids in plan[lv.id].values() for s in sids]
            offered = {s for lid, _, _, s in self.x if lid == lv.id}
            for sid in dict.fromkeys(chosen) if len(offered) >= len(chosen) else ():
                if chosen.count(sid) > 1:
                    params = {"level": lv.name, "sport": self.sports[sid].name}
                    out.append(Violation(rule="sport_again", levelId=lv.id, params=params,
                                         message=render("sport_again", params)))
        return out


def _run(m: cp_model.CpModel, limit: float, seed: int = 0, gap: float = 0.0) -> cp_model.CpSolver | None:
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.1, limit)
    solver.parameters.random_seed = seed
    solver.parameters.relative_gap_limit = gap
    # préparation courte et deux fils : sur un petit serveur, le temps va à la recherche et la mémoire reste bornée
    solver.parameters.num_workers = 2
    solver.parameters.cp_model_probing_level = 0
    solver.parameters.symmetry_level = 0
    solver.parameters.max_presolve_iterations = 1
    return solver if solver.solve(m) in (cp_model.OPTIMAL, cp_model.FEASIBLE) else None


def _hint(model: _Model, solver: cp_model.CpSolver) -> None:
    """Repart du dernier planning trouvé."""
    model.m.clear_hints()
    for var in [*model.x.values(), *model.y.values(), *model.u.values()]:
        model.m.add_hint(var, solver.value(var))


def _optimum(ws: Workspace) -> tuple[_Model, cp_model.CpSolver, bool] | None:
    """Optimum lexicographique : sports refaits, écarts d'hiver, sports prioritaires placés, puis sens de remplissage."""
    model = _Model(ws)
    big = len(model.prio_used) + 1
    bigger = big * (len(model.v) + 1)
    model.m.minimize(model.again_count * bigger + model.winter_count * big - model.prio_count)
    solver = _run(model.m, ws.settings.time_limit)
    if solver is None:
        return None
    proven = solver.best_objective_bound >= solver.objective_value - 0.5
    for count in (model.again_count, model.winter_count, model.prio_count):
        model.m.add(count == int(solver.value(count)))
    return model, solver, proven


def _first_places(model: _Model, solver: cp_model.CpSolver) -> cp_model.CpSolver:
    """Mêmes sports, mêmes horaires, mais chaque séance va dans le premier lieu de la liste qui est libre."""
    if all(len(sp.place_ids) < 2 for sp in model.ws.sports):
        return solver
    trial, goal = model.m.clone(), []
    for var in [*model.x.values(), *model.y.values()]:
        trial.add(var == solver.value(var))
    sport = {(lid, p, k): s for (lid, p, k, s), var in model.x.items() if solver.value(var)}
    for (qi, ci, p, pid), var in model.u.items():
        q = model.sessions[qi]
        order = model.sports[sport[q.level.id, p, activity(q.level, q.index)]].place_ids
        if solver.value(model.y[qi, ci]) and pid in order:
            goal.append(order.index(pid) * var)
    trial.minimize(sum(goal))
    return _run(trial, 2.0) or solver


def _variants(model: _Model, solver: cp_model.CpSolver) -> tuple[list[Solution], bool]:
    """Le meilleur planning, puis d'autres de même qualité, volontairement différents les uns des autres."""
    ws, m = model.ws, model.m
    limit = ws.settings.time_limit
    _hint(model, solver)
    late = lateness(ws, model.x)  # les sports prioritaires d'abord dans l'année, puis le sens de remplissage
    rows, days = len(ws.timetable.rows), len(ws.timetable.days)  # type: ignore[union-attr]
    m.minimize(late * (len(model.sessions) * rows * (days + 1) + 1) + model.fill)
    solver = _run(m, limit / 2, gap=0.0 if len(ws.levels) <= 4 else 0.02) or solver  # sans mieux, on garde le premier planning
    m.add(late <= int(solver.value(late)))
    solver = _first_places(model, solver)
    solutions = [model.extract(solver, 0)]
    seen = {_key(solutions[0])}
    # autour du meilleur remplissage : chaque séance peut s'en écarter d'environ un jour
    m.add(model.fill <= int(solver.value(model.fill)) + len(model.sessions) * len(ws.timetable.rows))  # type: ignore[union-attr]
    wanted = ws.settings.max_solutions
    rng = random.Random(1)
    deadline, repeats = time.monotonic() + limit / 2, 0
    while len(solutions) < wanted and repeats < 5 and time.monotonic() < deadline:
        # on rebat les cartes de quelques niveaux ou groupes de classes à la fois : rapide même avec 20 classes
        free = set(rng.sample([lv.id for lv in ws.levels], min(4, len(ws.levels))))
        _hint(model, solver)
        gc.collect()  # rend tout de suite la copie précédente (une vingtaine de Mo avec 20 classes)
        trial = m.clone()
        trial.minimize(sum(rng.randint(0, 20) * v for v in [*model.x.values(), *model.y.values()]))
        for owner, var in model.owned():
            if owner not in free:
                trial.add(var == solver.value(var))
        found = _run(trial, min(2.0, deadline - time.monotonic()), len(solutions))
        found = _first_places(model, found) if found else None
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
                         a.placements[0].place_id) for a in sol.assignments))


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
        # une seule classe, ou juste assez pour une barrette
        few = [x for x in ws.levels if x.name == lv.name][:max(together(ws, sp) for sp in ws.sports)]
        # un niveau seul n'a pas les partenaires d'une barrette entre niveaux : on ne la lui impose pas
        free = [sp.model_copy(update={"barrette": sp.barrette and not sp.barrette_mixed}) for sp in ws.sports]
        alone = ws.model_copy(update={"levels": few, "teachers": [], "sports": free})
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
        shares: dict[int, int] = {}  # séance -> part du lieu qu'elle prend
        for n, part, qi in model.load[(pid, _, (day, row), seg)]:
            shares[qi] = shares.get(qi, 0) + part * solver.value(n)
        levels = sorted({model.sessions[qi].level.name for qi, part in shares.items() if part})
        room = capacity.whole(place, model.cells[day, row]) // max(shares.values())
        sports = sorted({s.name for s in ws.sports if pid in s.place_ids})
        seen[pid] = issue("place_overloaded", target=pid, target_type="place", place=place.name,
                          levels=", ".join(levels), day=tt.days[day], time=tt.rows[row].start,  # type: ignore[union-attr]
                          segment=seg_fr[seg], capacity=room, sports=", ".join(sports))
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

    model, solver, proven = best
    solutions, truncated = _variants(model, solver)
    broken = len(solutions[0].violations)  # le même nombre pour toutes les variantes
    assign_all(ws, solutions, ws.settings.time_limit / 4)
    staffed = [s for s in solutions if all(v.rule != "no_teacher" for v in s.violations)]
    solutions = staffed or solutions  # une variante où il manque un professeur ne sert que s'il n'y a pas mieux
    for i, sol in enumerate(solutions):
        sol.index = i
    join(units, solutions)
    issues = issues + diag  # avertissements : sports ignorés car impossibles, etc.
    if broken:
        issues = issues + [issue("relaxed", severity="warning", count=broken)]
        if not proven:
            issues.append(issue("maybe_better", severity="warning", target_type="level"))
    return SolveResult(status="relaxed" if broken else "ok", solutions=solutions,
                       totalFound=len(solutions), truncated=truncated, issues=join_issues(units, issues))

"""Grille commune : heures, jours, et place d'un cours de professeur dans la grille."""

from __future__ import annotations

import re
import unicodedata
from itertools import pairwise

from .schemas import Cell, Lesson, TimeRow, Timetable, Workspace

DAYS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
_DAYS_EN = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_CLOCK = re.compile(r"^(\d{1,2})\s*(?:[hH:]\s*(\d{1,2})?)?(?::\d{2})?$")


def plain(text: str) -> str:
    """Minuscules, sans accents ni espaces superflus."""
    flat = unicodedata.normalize("NFKD", text)
    return " ".join("".join(ch for ch in flat if not unicodedata.combining(ch)).lower().split())


def to_minutes(text: str) -> int | None:
    """« 8h », « 8h30 », « 08:30 », « 8 » -> minutes depuis minuit."""
    m = _CLOCK.match(text.strip())
    if not m:
        return None
    h, mn = int(m.group(1)), int(m.group(2) or 0)
    return h * 60 + mn if h < 24 and mn < 60 else None


def fmt_time(m: int) -> str:
    return f"{m // 60}h{m % 60:02d}" if m % 60 else f"{m // 60}h"


def day_index(text: str) -> int | None:
    """« Lundi », « lun. », « Monday », « Lundi 4 sept. » -> 0…6"""
    word = re.split(r"[\s.]", plain(text), maxsplit=1)[0]
    for i, (fr, en) in enumerate(zip(DAYS, _DAYS_EN, strict=True)):
        if word in (fr.lower(), fr.lower()[:3], en, en[:3]):
            return i
    return None


def day_key(text: str) -> str:
    i = day_index(text)
    return plain(text) if i is None else DAYS[i]


def lesson_rows(tt: Timetable | None, le: Lesson) -> tuple[int, int, int, list[str]] | None:
    """(jour, première ligne, nombre de lignes, cellules) du cours dans la grille, ou None s'il n'y tient pas."""
    if tt is None:
        return None
    day = next((i for i, d in enumerate(tt.days) if day_key(d) == day_key(le.day)), None)
    bounds = [(to_minutes(r.start), to_minutes(r.end)) for r in tt.rows]
    rows = [i for i, (a, b) in enumerate(bounds) if a is not None and b is not None and le.start <= a and b <= le.end]
    if day is None or not rows or bounds[rows[0]][0] != le.start or bounds[rows[-1]][1] != le.end:
        return None
    slots = [c.slot_id for c in tt.cells
             if c.day == day and c.row <= rows[-1] and rows[0] < c.row + c.row_span]
    return day, rows[0], len(rows), slots


def _merge_rows(spans: set[tuple[int, int]]) -> list[tuple[int, int]]:
    """Créneaux communs : on coupe à chaque heure de début ou de fin, et on ne garde pas les trous (récréations)."""
    cuts = sorted({t for span in spans for t in span})
    return [(a, b) for a, b in pairwise(cuts) if any(x <= a and b <= y for x, y in spans)]


def extend_grid(ws: Workspace, spans: set[tuple[int, int]], lessons: list[Lesson]) -> None:
    """Agrandit la grille de ``ws`` (sur place) pour qu'elle contienne ces créneaux et ces cours. Les cases déjà
    fermées le restent, sauf sous un cours, et les disponibilités des lieux suivent les cases."""
    old = ws.timetable
    old_rows = [(to_minutes(r.start), to_minutes(r.end)) for r in old.rows] if old else []
    known = {(a, b) for a, b in old_rows if a is not None and b is not None and a < b}
    rows = _merge_rows(known | spans)
    names = list(old.days) if old else []
    present = {day_key(d) for d in names}
    wanted = {day_key(le.day) for le in lessons} | (set() if old else set(DAYS[:5]))
    names += [d for d in wanted if d not in present]
    names.sort(key=lambda d: 7 if day_index(d) is None else day_index(d))

    # ancienne cellule qui couvrait (jour, heure)
    before: dict[tuple[str, int], Cell] = {}
    for c in old.cells if old else []:
        for r in range(c.row, c.row + c.row_span):
            if old_rows[r] in known:
                for i, (a, b) in enumerate(rows):
                    if old_rows[r][0] <= a and b <= old_rows[r][1]:
                        before[day_key(old.days[c.day]), i] = c
    busy = {(day_key(le.day), i) for le in lessons for i, (a, b) in enumerate(rows) if le.start <= a and b <= le.end}
    cells = []
    moved: dict[str, str | None] = {}
    for d, name in enumerate(names):
        for i in range(len(rows)):
            key = (day_key(name), i)
            was = before.get(key)
            moved[f"{d}-{i}"] = was.slot_id if was else None
            cells.append(Cell(day=d, row=i, closed=bool(was and was.closed and key not in busy),
                              entries=was.entries if was else []))
    for p in ws.places:
        # nouvelle case (inconnue de l'ancienne grille) : disponible si le lieu l'est déjà partout ailleurs
        always = bool(old) and all(len(p.availability.get(c.slot_id, [])) == 4 for c in old.cells if not c.closed)
        fresh = ["Q1", "Q2", "Q3", "Q4"] if always else []
        p.availability = {new: segs for new, src in moved.items()
                          if (segs := list(p.availability.get(src, []) if src else fresh))}
        p.capacities = {new: p.capacities[src] for new, src in moved.items() if src in p.capacities}
    ws.timetable = Timetable(
        days=names, cells=cells, fileName=old.file_name if old else "",
        rows=[TimeRow(label=f"{fmt_time(a)} – {fmt_time(b)}", start=fmt_time(a), end=fmt_time(b), minutes=b - a)
              for a, b in rows])

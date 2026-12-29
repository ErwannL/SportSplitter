"""Une feuille Excel qui contient plusieurs professeurs, découpée en une feuille simple par professeur.

Deux présentations sont reconnues :

* **en colonnes** : chaque jour couvre plusieurs colonnes, une par professeur, avec son nom au-dessus de ses classes ;
* **en tableaux** : un tableau « Heures, Lundi, Mardi… » par professeur, les uns sous les autres ou côte à côte.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from openpyxl import Workbook

from .excel_io import fill_durations, parse_time_label
from .grid import day_index, fmt_time, plain, to_minutes
from .schemas import TimeRow

_TITLE = re.compile(r"(?i)^(?:emploi du temps\s*(?:de|d'|:)?|professeure?|prof|enseignante?|teacher)\b\.?\s*:?\s*")


@dataclass
class Team:
    sheets: list[tuple[str, object]]  # (professeur, feuille simple)
    ignored: list[dict] = field(default_factory=list)  # textes qui n'appartiennent à aucun professeur


def _text(sheet, r: int, c: int) -> str:
    value = sheet.cell(r, c).value
    return "" if value is None else str(value).strip()


def _days(sheet, r: int) -> list[tuple[int, int]]:
    """[(colonne, jour)] de cette ligne."""
    found = ((c, day_index(_text(sheet, r, c))) for c in range(1, sheet.max_column + 1) if _text(sheet, r, c))
    return [(c, d) for c, d in found if d is not None]


def split(sheet, is_class: Callable[[str], bool]) -> Team | None:
    """None si la feuille ne contient qu'un professeur (ou si sa présentation n'est pas reconnue)."""
    headers = [r for r in range(1, sheet.max_row + 1) if len({d for _, d in _days(sheet, r)}) > 1]
    if not headers:
        return None
    first = [d for _, d in _days(sheet, headers[0])]
    if len(headers) > 1 or len(set(first)) < len(first):
        return _tables(sheet, headers)
    return _columns(sheet, headers[0], is_class)


# ---------------------------------------------------------------- un tableau par professeur


def _is_time(value) -> bool:
    return value not in (None, "") and to_minutes(parse_time_label(value).start) is not None


def _tables(sheet, headers: list[int]) -> Team:
    out = Team([])
    top = 0  # dernière ligne du tableau précédent
    for i, r in enumerate(headers):
        limit = headers[i + 1] if i + 1 < len(headers) else sheet.max_row + 1
        groups: list[list[int]] = []
        seen: set[int] = set()
        for c, d in _days(sheet, r):
            if not groups or d in seen:  # le même jour revient : tableau suivant
                groups.append([])
                seen = set()
            groups[-1].append(c)
            seen.add(d)
        bottom = r
        for g, cols in enumerate(groups):
            hours = next((c for c in (cols[0] - 1, 1) if c and any(_is_time(sheet.cell(y, c).value) for y in range(r + 1, limit))), 1)
            end = max((y for y in range(r + 1, limit) if _is_time(sheet.cell(y, hours).value)), default=r)
            bottom = max(bottom, end)
            right = groups[g + 1][0] if g + 1 < len(groups) else sheet.max_column + 1
            titles = [_text(sheet, y, c) for y in range(top + 1, r) for c in range(1 if g == 0 else hours, right)]
            corner = _text(sheet, r, hours)
            if corner and not plain(corner).startswith(("heure", "hour", "horaire")):
                titles.append(corner)
            name = next((n for t in titles if (n := _TITLE.sub("", t).strip())), "")
            out.sheets.append((name, _copy(sheet, [r, *range(r + 1, end + 1)], [hours, *cols])))
        top = bottom
    return out


def _copy(sheet, rows: list[int], cols: list[int]):
    """Feuille réduite à ces lignes et colonnes, cellules fusionnées comprises."""
    new = Workbook().active
    for y, r in enumerate(rows, 1):
        for x, c in enumerate(cols, 1):
            new.cell(y, x).value = sheet.cell(r, c).value
    for m in sheet.merged_cells.ranges:
        ys = [y for y, r in enumerate(rows, 1) if m.min_row <= r <= m.max_row]
        if m.min_col in cols and ys and len(ys) > 1:
            x = cols.index(m.min_col) + 1
            new.merge_cells(start_row=ys[0], end_row=ys[-1], start_column=x, end_column=x)
    return new


# ---------------------------------------------------------------- une colonne par professeur dans chaque jour


def _blocks(sheet, top: int) -> dict[int, TimeRow]:
    """Ligne -> créneau, d'après la première colonne (cellules souvent fusionnées sur plusieurs lignes)."""
    tall = {m.min_row: m.max_row for m in sheet.merged_cells.ranges if m.min_col == 1}
    starts = [r for r in range(top + 1, sheet.max_row + 1) if _is_time(sheet.cell(r, 1).value)]
    slots = [parse_time_label(sheet.cell(r, 1).value) for r in starts]
    fill_durations(slots)
    out: dict[int, TimeRow] = {}
    for i, r in enumerate(starts):
        # une heure sur une seule cellule vaut jusqu'à la suivante
        last = tall.get(r) or (starts[i + 1] - 1 if i + 1 < len(starts) else sheet.max_row)
        out.update(dict.fromkeys(range(r, last + 1), slots[i]))
    return out


def _below(sheet, r: int, c: int) -> str:
    """Premier texte sous cette case."""
    return next((t for y in range(r + 1, sheet.max_row + 1) if (t := _text(sheet, y, c))), "")


def _columns(sheet, header: int, is_class: Callable[[str], bool]) -> Team | None:
    days = _days(sheet, header)
    wide = {m.min_col: m.max_col for m in sheet.merged_cells.ranges if m.min_row == header}
    day_of: dict[int, int] = {}
    for i, (c, _) in enumerate(days):
        last = days[i + 1][0] - 1 if i + 1 < len(days) else wide.get(c, sheet.max_column)
        day_of.update(dict.fromkeys(range(c, last + 1), i))
    if len(day_of) == len(days):
        return None  # une seule colonne par jour

    # une classe écrite sur plusieurs colonnes fusionnées : ces professeurs l'ont ensemble
    spread = {(m.min_row, c): m.min_col for m in sheet.merged_cells.ranges for c in range(m.min_col + 1, m.max_col + 1)}
    blocks = _blocks(sheet, header)
    names: dict[int, str] = {}  # colonne -> professeur en cours
    known: dict[str, str] = {}
    lessons: dict[str, dict[tuple[int, int], list[str]]] = {}
    out = Team([])
    for r in range(header + 1, sheet.max_row + 1):
        row = {c: t for c in day_of if (t := _text(sheet, r, c))}
        words = {c: t for c, t in row.items() if not is_class(t)}
        # ligne de noms : la première sous les jours, puis toute ligne où revient un de ces noms
        if words and (not known and not lessons or any(plain(t) in known for t in words.values())):
            # un texte nouveau sans classe dessous (« Compétitions UNSS ») n'est pas un professeur
            others = {c: t for c, t in words.items() if known and plain(t) not in known and not is_class(_below(sheet, r, c))}
            for c in words.keys() - others.keys():
                names[c] = known.setdefault(plain(words[c]), " ".join(words[c].split()))
            words = others
        slot = blocks.get(r)
        timed = slot is not None and slot.minutes > 0
        for c, day in day_of.items():
            text = row.get(c) or _text(sheet, r, spread.get((r, c), c))
            if c in words or (is_class(text) and c in row and not (timed and c in names)):
                out.ignored.append({"day": _text(sheet, header, days[day][0]), "time": slot.start if slot else "",
                                    "text": " ".join(text.split())})
            elif is_class(text) and timed and c in names:
                start = to_minutes(slot.start)
                lessons.setdefault(names[c], {}).setdefault((day, start), []).append(text)
    if len(lessons) < 2:
        return None

    slots = sorted({(to_minutes(b.start), to_minutes(b.end)) for b in blocks.values() if b.minutes})
    for name, cells in lessons.items():
        new = Workbook().active
        new.append(["Heures", *[_text(sheet, header, c) for c, _ in days]])
        for a, b in slots:
            new.append([f"{fmt_time(a)} - {fmt_time(b)}", *["\n".join(cells.get((d, a), [])) or None for d in range(len(days))]])
        out.sheets.append((name, new))
    return out

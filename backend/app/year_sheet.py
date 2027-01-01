"""Toute l'année sur une page, comme les équipes d'EPS l'affichent : une colonne par professeur, un bloc par heure,
une ligne par période, la couleur du lieu. Seulement quand les emplois du temps des professeurs fixent les horaires."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import ceil

from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.styles import Alignment, Border, Font, GradientFill, PatternFill, Side
from openpyxl.styles.fills import Stop
from openpyxl.utils import get_column_letter

from .messages import render
from .schemas import MODE_PERIODS, PERIODS, Place, Solution, Workspace

DAY, WHO = "1E293B", "E2E8F0"  # jours et professeurs en gris : seules les couleurs des lieux ressortent
THIN, THICK = Side(style="thin", color="94A3B8"), Side(style="medium", color="0F172A")
WIDTH = 18  # « TENNIS DE TABLE » tient sur une ligne
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)


@dataclass
class Course:
    """Les cours d'un professeur à une heure : semaine -> classes, et (semaine, numéro de période) -> sport, lieu et classes en
    barrette avec elles."""

    row: int
    end: int
    classes: dict[int, list[str]] = field(default_factory=dict)
    lines: dict[tuple[int, int], tuple[str, Place, set[str]]] = field(default_factory=dict)
    count: int = 0  # nombre de périodes dans l'année


def partners(ws: Workspace, sol: Solution, segment: str | None = None):
    """Barrette : pour une séance, les autres classes qui font le même sport au même endroit et au même moment."""
    paired, names = {s.id for s in ws.sports if s.barrette}, {c.id: c.name for c in ws.classes}
    there: dict[tuple, list] = {}
    for a in sol.assignments:
        if a.sport_id in paired and a.class_id in names:
            for pl in a.placements:
                there.setdefault((a.sport_id, pl.place_id, a.week, a.day), []).append((a, set(pl.teacher_ids)))

    def of(a, pl) -> set[str]:
        when = {segment} if segment else set(PERIODS[a.period])
        return {names[b.class_id] for b, who in there.get((a.sport_id, pl.place_id, a.week, a.day), [])
                if b.class_id != a.class_id and not who & set(pl.teacher_ids) and when & set(PERIODS[b.period])
                and a.row < b.row + b.span and b.row < a.row + a.span}
    return of


def year_table(ws: Workspace, sol: Solution, segment: str | None = None, teacher: str | None = None) -> tuple[list[int], list[tuple[int, dict[tuple[int, int], tuple[str, Course]]]]]:
    """Nombre de colonnes de chaque jour, puis les blocs : ligne de départ -> {(jour, colonne): (professeur, cours)}.
    ``segment`` : une seule période de l'année ; ``teacher`` : un seul professeur."""
    classes, levels = {c.id: c.name for c in ws.classes}, {lv.id: lv for lv in ws.levels}
    sports, places = {s.id: s.name for s in ws.sports}, {p.id: p for p in ws.places}
    order, others = {t.id: i for i, t in enumerate(ws.teachers)}, partners(ws, sol, segment)
    found: dict[tuple[int, int, str], Course] = {}
    for a in sol.assignments:
        if segment and segment not in PERIODS[a.period]:
            continue
        periods = [a.period] if segment else MODE_PERIODS[levels[a.level_id].mode]
        name = classes.get(a.class_id or "", levels[a.level_id].name)
        for pl in a.placements:
            for tid in [t for t in pl.teacher_ids if teacher in (None, t)]:
                c = found.setdefault((a.row, a.day, tid), Course(a.row, a.row + a.span))
                c.end, c.count = max(c.end, a.row + a.span), max(c.count, len(periods))
                if name not in c.classes.setdefault(a.week, []):
                    c.classes[a.week].append(name)
                key = a.week, periods.index(a.period)
                known = c.lines[key][2] if key in c.lines else set()
                c.lines[key] = (sports[a.sport_id] + (" *" if a.instead_of else ""), places[pl.place_id], known | others(a, pl))

    lanes = [0] * len(ws.timetable.days)  # type: ignore[union-attr]
    blocks = []
    usual: dict[tuple[int, str], int] = {}  # colonne habituelle d'un professeur ce jour-là
    starts = sorted({row for row, _, _ in found})
    for day in range(len(lanes)):
        lanes[day] = max((sum(r == s and d == day for r, d, _ in found) for s in starts), default=0)
    for start in starts:
        cells: dict[tuple[int, int], tuple[str, Course]] = {}
        for day in range(len(lanes)):
            here = sorted((t for r, d, t in found if (r, d) == (start, day)), key=lambda t: ((day, t) not in usual, order[t]))
            for tid in here:
                free = [k for k in range(lanes[day]) if (day, k) not in cells]
                lane = usual.get((day, tid), free[0])
                lane = lane if lane in free else free[0]
                usual.setdefault((day, tid), lane)
                cells[day, lane] = (tid, found[start, day, tid])
        blocks.append((start, cells))
    return lanes, blocks


def by_week(values: list[str]) -> str:
    """Semaine A / semaine B : « 4F/4D », « /3C » (semaine B seulement), ou une seule fois si c'est pareil."""
    return values[0] if len(set(values)) == 1 else "/".join(values)


def _hex(color: str) -> str:
    c = color.lstrip("#")
    return ("".join(ch * 2 for ch in c) if len(c) == 3 else c)[:6].upper() or "FFFFFF"


def _text_color(color: str) -> str:
    """Noir ou blanc, le plus lisible sur cette couleur (même règle qu'à l'écran)."""
    c = _hex(color)
    part = [(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4) for v in (int(c[k:k + 2], 16) / 255 for k in (0, 2, 4))]
    return "000000" if 0.2126 * part[0] + 0.7152 * part[1] + 0.0722 * part[2] > 0.25 else "FFFFFF"


def _height(text: str) -> int:
    """Nombre de lignes que prend un texte dans une colonne."""
    return sum(max(1, ceil(len(part) / WIDTH)) for part in text.split("\n"))


def _paint(cell, colors: list[str]) -> None:
    """Couleur du lieu ; deux lieux selon la semaine : les deux couleurs, de haut en bas."""
    cell.font = Font(bold=True, size=11, color=_text_color(colors[0]))
    cell.fill = (PatternFill("solid", fgColor=colors[0]) if len(set(colors)) == 1
                 else GradientFill(type="linear", degree=90, stop=(Stop(colors[0], 0), Stop(colors[0], 0.45),
                                                                   Stop(colors[-1], 0.55), Stop(colors[-1], 1))))


def _course_text(found: list[tuple[str, Place, set[str]] | None], detail: bool, together: str):
    """Sport (et lieu) d'une case, et les classes en barrette avec elle. Semaines A et B différentes : l'une sous l'autre, chacune lisible sur sa couleur."""
    def pals(*lines) -> str:
        who = by_week([", ".join(sorted(x[2])) for x in lines if x] or [""])
        return f"\n{together} {who}" if who else ""

    names = [(f"{x[0]}\n{x[1].name}" if detail else x[0]) if x else "" for x in found]
    if len({(x[0], x[1].id) if x else None for x in found}) == 1 or not all(found):
        return (by_week(names) if not detail or all(found) else
                "\n".join(f"{'AB'[w]} : {n}" for w, n in enumerate(names) if n)) + pals(*found)
    if detail:
        names = [f"{'AB'[w]} : {n}" for w, n in enumerate(names)]
    names = [n + pals(x) for n, x in zip(names, found, strict=True)]
    return CellRichText(*[TextBlock(InlineFont(b=True, sz=11, color=_text_color(x[1].color)), n + ("" if w or detail else "/") + ("" if w else "\n"))
                          for w, (x, n) in enumerate(zip(found, names, strict=True)) if x])


def write_year(sheet, ws: Workspace, sol: Solution, labels: dict[str, str], lang: str, broken: bool = False,
               segment: str | None = None, teacher: str | None = None) -> None:
    """Toute l'année ; ou une période, ou un professeur : il y a alors la place d'écrire aussi le lieu."""
    lanes, blocks = year_table(ws, sol, segment, teacher)
    if not blocks:
        return
    detail = bool(segment or teacher)
    rows, names = ws.timetable.rows, {t.id: t.name for t in ws.teachers}  # type: ignore[union-attr]
    first = [2 + sum(lanes[:d]) for d in range(len(lanes))]
    last = 1 + sum(lanes)

    def put(r: int, c: int, value, size: int = 11, fill: str = "", bold: bool = True):
        cell = sheet.cell(r, c, value)
        cell.font, cell.alignment = Font(bold=bold, size=size), CENTER
        if fill:
            cell.fill = PatternFill("solid", fgColor=fill)
        return cell

    def dark(cell):
        cell.fill, cell.font = PatternFill("solid", fgColor=DAY), Font(bold=True, size=cell.font.sz, color="FFFFFF")

    dark(put(1, 1, labels[segment] if segment else labels["hours"], 12))
    for d, day in enumerate(ws.timetable.days):  # type: ignore[union-attr]
        if lanes[d]:
            dark(put(1, first[d], day.upper(), 16))
            sheet.merge_cells(start_row=1, end_row=1, start_column=first[d], end_column=first[d] + lanes[d] - 1)
    sheet.row_dimensions[1].height = 26
    top = 2
    edges = [1]  # dernière ligne de chaque bloc
    for start, cells in blocks:
        end = max(c.end for _, c in cells.values())
        count = max(c.count for _, c in cells.values())
        put(top, 1, f"{rows[start].start}\n–\n{rows[end - 1].end}", 14)
        sheet.merge_cells(start_row=top, end_row=top + 1 + count, start_column=1, end_column=1)
        for (d, lane), (tid, course) in cells.items():
            col, weeks = first[d] + lane, range(sol.weeks)
            put(top, col, names[tid], 11, WHO)
            who = by_week([" + ".join(course.classes.get(w, [])) for w in weeks])
            other = f"\n({rows[start].start} – {rows[course.end - 1].end})" if course.end != end else ""
            put(top + 1, col, who + other, 14 if not other else 11)
            for i in range(course.count):
                found = [course.lines.get((w, i)) for w in weeks]
                cell = put(top + 2 + i, col, _course_text(found, detail, labels["with"]))
                _paint(cell, [_hex(x[1].color) for x in found if x] or ["FFFFFF"])
        for r in range(top, top + 2 + count):  # la hauteur suit la case la plus remplie
            text = max(_height(str(sheet.cell(r, c).value or "")) for c in range(2, last + 1))
            sheet.row_dimensions[r].height = max(28 if r < top + 2 else 38, 19 * text)
        top += 2 + count
        edges.append(top - 1)
    for r in range(1, top):
        for c in range(1, last + 1):
            sheet.cell(r, c).border = Border(left=THICK if c in (1, *first) else THIN, right=THICK if c == last else THIN,
                                             top=THICK if r == 1 or r - 1 in edges else THIN,
                                             bottom=THICK if r in edges else THIN)
    _legend(sheet, ws, sol, labels, top + 1, segment, teacher)
    if broken and sol.violations:
        r = top + 3 + max(len(ws.places), 4)
        sheet.cell(r, 1, labels["broken"]).font = Font(bold=True, color="B91C1C")
        for k, v in enumerate(sol.violations):
            sheet.cell(r + 1 + k, 1, render(v.rule, v.params, lang) if v.params else v.message)
    sheet.column_dimensions["A"].width = 11
    for c in range(2, max(last, 5 if teacher else 13) + 1):
        sheet.column_dimensions[get_column_letter(c)].width = WIDTH + (4 if detail else 1)
    sheet.freeze_panes = "B2"
    sheet.page_setup.orientation, sheet.page_setup.paperSize = "portrait" if teacher else "landscape", 9
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_margins.left = sheet.page_margins.right = sheet.page_margins.top = sheet.page_margins.bottom = 0.3


def _legend(sheet, ws: Workspace, sol: Solution, labels: dict[str, str], top: int, segment: str | None,
            teacher: str | None) -> None:
    """Couleur de chaque lieu, et ce que veut dire chaque ligne (T1, T2… ou P1, P2…) selon le niveau."""
    def text(r: int, c: int, value: str, width: int = 2, bold: bool = False):
        cell = sheet.cell(r, c, value)
        cell.font, cell.alignment = Font(bold=bold, size=11), Alignment(horizontal="left", vertical="center")
        sheet.merge_cells(start_row=r, end_row=r, start_column=c, end_column=c + width - 1)
        return cell

    text(top, 2, labels["place"], bold=True)
    shown = [(a.level_id, pl.place_id) for a in sol.assignments for pl in a.placements
             if (not segment or segment in PERIODS[a.period]) and (not teacher or teacher in pl.teacher_ids)]
    used = {place for _, place in shown}
    for k, place in enumerate(p for p in ws.places if p.id in used):
        cell = text(top + 1 + k, 2, place.name + (f" ({labels['outside']})" if place.outdoor else ""))
        _paint(cell, [_hex(place.color)])
    step = 2 if teacher else 3  # une feuille de professeur n'a que quelques colonnes
    col = 2 + step
    planned = {level for level, _ in shown}
    for mode, periods in MODE_PERIODS.items():
        levels = [lv.name for lv in ws.levels if lv.mode == mode and lv.id in planned]
        if not levels or segment:
            continue
        text(top, col, f"{labels['lines']} {', '.join(levels)}", bold=True)
        for i, p in enumerate(periods):
            begin, stop = (labels[PERIODS[p][k]].split(" - ")[k] for k in (0, -1))
            text(top + 1 + i, col, f"{i + 1} = {p} : {begin} - {stop}")
        col += step
    if sol.weeks > 1:
        text(top + (5 if teacher else 0), col - (step if teacher else 0), labels["ab"], step)

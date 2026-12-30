"""Import des emplois du temps des professeurs, classes déjà dedans : un fichier ou une feuille par professeur, ou
tous sur la même feuille (voir ``team_sheets``)."""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable

from pydantic import Field

from .excel_io import TimetableError, open_workbook, parse_sheet
from .grid import day_key, extend_grid, fmt_time, plain, to_minutes
from .schemas import Camel, Lesson, Level, SchoolClass, Teacher, Workspace, class_name
from .team_sheets import split as split_team

# Programme habituel du collège : 6e, une activité différente par séance et par trimestre (6 dans l'année) ;
# 5e, 4e et 3e, la même activité aux deux séances de la semaine et 4 activités dans l'année.
LEVEL_DEFAULTS: dict[str, dict] = {
    "6e": {"mode": "trimestre", "perSession": True, "cycle": [[120, 120]]},
    "5e": {"mode": "cycles", "cycle": [[120, 60]]},
    "4e": {"mode": "cycles", "cycle": [[120, 60]]},
    "3e": {"mode": "cycles", "cycle": [[120, 60]]},
}
MAX_BREAK = 30  # une récréation ne coupe pas un cours en deux (minutes)

# (niveau, motif) ; le groupe « s » est la lettre ou le numéro de la classe, texte déjà passé dans ``plain``
_SUFFIX = r"\s*[-.]?\s*(?P<s>[a-z]?\d{0,2}|\d{0,2}[a-z]?)"
_LEVELS = [
    *[(f"{n}e", re.compile(rf"{n}\s*(?:ieme|eme|em|e|°|o){_SUFFIX}")) for n in range(3, 7)],
    *[(f"{n}e", re.compile(rf"{n}\s*(?P<s>[a-z]|0?\d|[a-z]\d)")) for n in range(3, 7)],
    ("2nde", re.compile(rf"2\s*(?:nde|nd|de){_SUFFIX}")),
    ("2nde", re.compile(r"2\s*(?P<s>[a-df-z])")),
    ("1re", re.compile(rf"1\s*(?:ere|re){_SUFFIX}")),
    ("1re", re.compile(r"1\s*(?P<s>[a-df-z])")),
    ("Terminale", re.compile(rf"(?:terminale|term|tale|tle){_SUFFIX}")),
]
_ORDER = ["6e", "5e", "4e", "3e", "2nde", "1re", "Terminale"]
_WEEK = re.compile(r"\(?\b(?:semaine|sem|s|week|w)\s*[.\-]?\s*(?P<w>[ab])\b\)?\.?")
_INSIDE = re.compile(r"\b[3-6]\s?(?:ieme|eme|em|e|°)\s?[a-z0-9]?\d?\b")
_SEPARATORS = re.compile(r"[,;\n+/&|]|\s-\s|\bet\b")
_LETTER = re.compile(r"[3-6]\s?[a-df-z]")  # « 6A », « 5F »
_LETTER_E = re.compile(r"([3-6])\s?e")
_GENERIC = re.compile(r"(?:feuil(?:le)?|sheet|edt|emploi du temps|page)?\s*\d*")


class FileProblem(Camel):
    file: str
    message: str


class Ignored(Camel):
    teacher: str
    day: str
    time: str
    text: str


class Imported(Camel):
    id: str
    name: str
    lessons: int
    classes: list[str]


class ImportResult(Camel):
    workspace: Workspace
    teachers: list[Imported] = Field(default_factory=list)
    ignored: list[Ignored] = Field(default_factory=list)
    problems: list[FileProblem] = Field(default_factory=list)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def uses_letters(texts: Iterable[str]) -> bool:
    """Les classes sont-elles écrites « 6A, 6B… » ? Alors « 6E » est la 5e classe de 6ème, pas le niveau."""
    return any(_LETTER.fullmatch(plain(t)) for text in texts for t in _SEPARATORS.split(text))


def split_class(text: str, letters: bool = False) -> tuple[str, str] | None:
    """« 6ème A », « 6°a », « 6A », « 601 » -> (niveau « 6e », « A » / « 1 »). « 6E » : voir ``uses_letters``."""
    flat = plain(text)
    if letters and (e := _LETTER_E.fullmatch(flat)):
        return f"{e.group(1)}e", "E"
    for level, rx in _LEVELS:
        m = rx.fullmatch(flat)
        if m:
            suffix = m.group("s").upper()
            return level, suffix.lstrip("0") or suffix
    return None


def canonical_level(name: str) -> str:
    found = split_class(name)
    return found[0] if found and not found[1] else plain(name)


Found = list[tuple[str, str]]


def read_weeks(text: str, levels: list[str], letters: bool = False) -> tuple[list[tuple[Found, str]], list[str]]:
    """Cours d'une case [(classes, semaine)] et textes qui ne sont pas des classes. « 5F/5E » = 5F en semaine A et 5E en
    semaine B ; « /5C » = 5C en semaine B seulement ; « 5C/ » = en semaine A seulement."""
    sides = text.split("/")
    if len(sides) == 2 and not _WEEK.search(plain(text)):
        (a, _, no_a), (b, _, no_b) = (read_cell(x, levels, letters) for x in sides)
        if not no_a and not no_b and a != b:
            return [(found, week) for found, week in ((a, "A"), (b, "B")) if found], []
    found, week, other = read_cell(text, levels, letters)
    return ([(found, week)] if found else []), other


def read_cell(text: str, levels: list[str], letters: bool = False) -> tuple[Found, str, list[str]]:
    """Classes d'une case [(niveau, nom)], semaine (all, A, B) et textes qui ne sont pas des classes."""
    week = "all"
    flat = text
    m = _WEEK.search(plain(text))
    if m:
        week = m.group("w").upper()
        flat = _WEEK.sub(" ", plain(text))
    found: list[tuple[str, str]] = []
    other: list[str] = []
    for raw in _SEPARATORS.split(flat):
        token = re.sub(r"(?i)\b(?:eps|classe|groupe)\b", " ", raw).strip(" :.-()")
        if not token:
            continue
        hit = split_class(token, letters)
        if hit:
            found.append((hit[0], class_name(hit[0] + (("" if hit[0][0].isdigit() and hit[1][:1].isalpha() else " ") + hit[1]
                                                       if hit[1] else ""))))
            continue
        # niveau déjà créé par l'utilisateur : « CM1 B » -> CM1
        named = next((lv for lv in sorted(levels, key=len, reverse=True)
                      if re.fullmatch(rf"{re.escape(plain(lv))}\s*\w{{0,3}}", plain(token))), None)
        if named:
            found.append((named, token))
            continue
        inside = [split_class(x) for x in _INSIDE.findall(plain(token))]  # « Gymnase 6eA M. Dupont »
        if inside:
            found += [(x[0], class_name(x[0] + x[1])) for x in inside if x]
        else:
            other.append(token)
    return list(dict.fromkeys(found)), week, other


def _teacher_name(sheet, file_name: str, alone: bool) -> str:
    """Case « Professeur : X », sinon nom de la feuille (classeur à plusieurs feuilles), sinon nom du fichier."""
    for r in range(1, 4):
        for c in range(1, 4):
            text = str(sheet.cell(r, c).value or "").strip()
            m = re.match(r"(?i)^(?:professeure?|prof|enseignante?|teacher)\b\.?\s*(?:d'eps\s*)?:?\s*(.*)$", text)
            if m:
                name = m.group(1).strip() or str(sheet.cell(r, c + 1).value or "").strip()
                if name:
                    return name
    title = sheet.title.strip()
    if not alone and not _GENERIC.fullmatch(plain(title)):
        return title
    stem = re.sub(r"\.[a-z]+$", "", file_name.replace("\\", "/").rsplit("/", 1)[-1], flags=re.IGNORECASE)
    clean = re.sub(r"(?i)emplois?[\s_-]*du[\s_-]*temps|\bedt\b|edt[_-]|[_-]edt\b|\(\d+\)|\b20\d\d\b", " ", stem)
    clean = " ".join(re.sub(r"[_]+", " ", clean).split()).strip(" -")
    name = clean or "Professeur"
    return name if alone else f"{name} {title}"


def _read_sheet(sheet, levels: list[str], letters: bool) -> tuple[set[tuple[int, int]], list[dict], list[dict]]:
    """(créneaux de la grille, cours, textes ignorés)"""
    tt, texts = parse_sheet(sheet)
    bounds = [(to_minutes(r.start), to_minutes(r.end)) for r in tt.rows]
    if any(a is None or b is None or a >= b for a, b in bounds):
        raise TimetableError("Heures illisibles dans la première colonne (écrivez « 8h - 9h » ou « 8h30 - 10h »).")
    span = {(c.day, c.row): c.row_span for c in tt.cells}
    lessons: list[dict] = []
    ignored: list[dict] = []
    for (d, r), text in sorted(texts.items()):
        if plain(text) in {"x", "ferme", "fermee", "closed", "-", "/"}:
            continue
        start, end = bounds[r][0], bounds[r + span[d, r] - 1][1]
        parts, other = read_weeks(text, levels, letters)
        if not parts:
            ignored += [{"day": tt.days[d], "time": fmt_time(start), "text": t} for t in other]
        for found, week in parts:
            # case suivante de la même classe : c'est le même cours
            last = next((x for x in reversed(lessons) if x["day"] == tt.days[d] and x["found"] == found
                         and x["week"] == week and 0 <= start - x["end"] <= MAX_BREAK), None)
            if last:
                last["end"] = end
            else:
                lessons.append({"day": tt.days[d], "start": start, "end": end, "found": found, "week": week})
    return set(bounds), lessons, ignored


def _one_by_one(books: list[tuple[str, list]], ws: Workspace, letters: bool, out: ImportResult):
    """Une feuille par professeur : (fichier, feuille, nom à afficher en cas de problème, professeur s'il est écrit)."""
    def is_class(text: str) -> bool:
        return bool(read_weeks(text, [lv.name for lv in ws.levels], letters)[0])

    for file_name, sheets in books:
        for sheet in sheets:
            label = file_name if len(sheets) == 1 else f"{file_name} · {sheet.title}"
            team = split_team(sheet, is_class)
            if team is None:
                yield file_name, sheet, label, ""
                continue
            out.ignored += [Ignored(teacher=sheet.title, **x) for x in team.ignored]
            for i, (name, one) in enumerate(team.sheets, 1):
                yield file_name, one, f"{label} · {name or i}", name or f"Professeur {i}"


def import_files(ws: Workspace, files: list[tuple[str, bytes]]) -> ImportResult:
    """Lit tous les fichiers ; un fichier illisible n'empêche pas les autres. Un professeur déjà connu est remplacé."""
    ws = ws.model_copy(deep=True)
    known_levels = len(ws.levels)
    out = ImportResult(workspace=ws)
    spans: set[tuple[int, int]] = set()
    batch: set[str] = set()  # professeurs lus dans cet import
    books: list[tuple[str, list]] = []
    for file_name, data in files:
        try:
            books.append((file_name, open_workbook(data).worksheets))
        except TimetableError as exc:
            out.problems.append(FileProblem(file=file_name, message=str(exc)))
    letters = uses_letters([*(c.name for c in ws.classes), *(
        str(v) for _, sheets in books for sheet in sheets
        for row in sheet.iter_rows(min_col=2, values_only=True) for v in row if v is not None)])
    for file_name, sheet, label, given in _one_by_one(books, ws, letters, out):
        try:
            bounds, lessons, ignored = _read_sheet(sheet, [lv.name for lv in ws.levels], letters)
        except TimetableError as exc:
            if label == file_name or sheet.max_row > 1:  # feuille vide d'un classeur : rien à signaler
                out.problems.append(FileProblem(file=label, message=str(exc)))
            continue
        name = given or _teacher_name(sheet, file_name, label == file_name)
        out.ignored += [Ignored(teacher=name, **x) for x in ignored]
        if not lessons:
            out.problems.append(FileProblem(file=label, message="Aucune classe trouvée dans cet emploi du temps."))
            continue
        if plain(name) in batch:  # deux fichiers sans nom distinct : deux professeurs
            n = 2
            while plain(f"{name} {n}") in batch:
                n += 1
            name = f"{name} {n}"
        batch.add(plain(name))
        spans |= bounds
        teacher = _teacher(ws, name)
        teacher.lessons = [Lesson(day=day_key(x["day"]), start=x["start"], end=x["end"], week=x["week"],
                                  classIds=[_class(ws, lv, cls) for lv, cls in x["found"]]) for x in lessons]
        out.teachers.append(Imported(id=teacher.id, name=teacher.name, lessons=len(teacher.lessons),
                                     classes=sorted({cls for x in lessons for _, cls in x["found"]})))
    if out.teachers:
        extend_grid(ws, spans, [le for t in ws.teachers for le in t.lessons])
        used = {c for t in ws.teachers for le in t.lessons for c in le.class_ids}
        ws.classes = sorted((c for c in ws.classes if c.id in used), key=lambda c: plain(c.name))
        ws.levels[known_levels:] = sorted(ws.levels[known_levels:], key=lambda lv: _ORDER.index(lv.name)
                                          if lv.name in _ORDER else len(_ORDER))
        ws.preferences.scheduling = "fixed"
        ws.preferences.saturday = any(day_key(d) == "Samedi" for d in ws.timetable.days)  # type: ignore[union-attr]
    return out


def _teacher(ws: Workspace, name: str) -> Teacher:
    for t in ws.teachers:
        if plain(t.name) == plain(name):
            return t
    ws.teachers.append(Teacher(id=new_id("prf"), name=name))
    return ws.teachers[-1]


def _class(ws: Workspace, level: str, name: str) -> str:
    for c in ws.classes:
        if plain(c.name) == plain(name):
            return c.id
    known = next((lv for lv in ws.levels if canonical_level(lv.name) == canonical_level(level)), None)
    if known is None:
        known = Level(id=new_id("lvl"), name=level, **LEVEL_DEFAULTS.get(level, {}))
        ws.levels.append(known)
    ws.classes.append(SchoolClass(id=new_id("cls"), name=name, levelId=known.id))
    return ws.classes[-1].id

"""Import des emplois du temps des professeurs : un fichier (ou une feuille) par professeur, classes déjà dedans."""

from __future__ import annotations

import re
import uuid

from pydantic import Field

from .excel_io import TimetableError, open_workbook, parse_sheet
from .grid import day_key, extend_grid, fmt_time, plain, to_minutes
from .schemas import Camel, Lesson, Level, SchoolClass, Teacher, Workspace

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
    ("1re", re.compile(rf"1\s*(?:ere|re){_SUFFIX}")),
    ("Terminale", re.compile(rf"(?:terminale|term|tale|tle){_SUFFIX}")),
]
_ORDER = ["6e", "5e", "4e", "3e", "2nde", "1re", "Terminale"]
_WEEK = re.compile(r"\(?\b(?:semaine|sem|s|week|w)\s*[.\-]?\s*(?P<w>[ab])\b\)?\.?")
_INSIDE = re.compile(r"\b[3-6]\s?(?:ieme|eme|em|e|°)\s?[a-z0-9]?\d?\b")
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


def split_class(text: str) -> tuple[str, str] | None:
    """« 6ème A », « 6°a », « 6A », « 601 » -> (niveau « 6e », « A » / « 1 »)."""
    flat = plain(text)
    for level, rx in _LEVELS:
        m = rx.fullmatch(flat)
        if m:
            suffix = m.group("s").upper()
            return level, suffix.lstrip("0") or suffix
    return None


def canonical_level(name: str) -> str:
    found = split_class(name)
    return found[0] if found and not found[1] else plain(name)


def read_cell(text: str, levels: list[str]) -> tuple[list[tuple[str, str]], str, list[str]]:
    """Classes d'une case [(niveau, nom)], semaine (all, A, B) et textes qui ne sont pas des classes."""
    week = "all"
    flat = text
    m = _WEEK.search(plain(text))
    if m:
        week = m.group("w").upper()
        flat = _WEEK.sub(" ", plain(text))
    found: list[tuple[str, str]] = []
    other: list[str] = []
    for raw in re.split(r"[,;\n+/&|]|\s-\s|\bet\b", flat):
        token = re.sub(r"(?i)\b(?:eps|classe|groupe)\b", " ", raw).strip(" :.-()")
        if not token:
            continue
        hit = split_class(token)
        if hit:
            found.append((hit[0], hit[0] + (("" if hit[0][0].isdigit() and hit[1][:1].isalpha() else " ") + hit[1]
                                            if hit[1] else "")))
            continue
        # niveau déjà créé par l'utilisateur : « CM1 B » -> CM1
        named = next((lv for lv in sorted(levels, key=len, reverse=True)
                      if re.fullmatch(rf"{re.escape(plain(lv))}\s*\w{{0,3}}", plain(token))), None)
        if named:
            found.append((named, token))
            continue
        inside = [split_class(x) for x in _INSIDE.findall(plain(token))]  # « Gymnase 6eA M. Dupont »
        if inside:
            found += [(x[0], x[0] + x[1]) for x in inside if x]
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


def _read_sheet(sheet, levels: list[str]) -> tuple[set[tuple[int, int]], list[dict], list[dict]]:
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
        found, week, other = read_cell(text, levels)
        if not found:
            ignored += [{"day": tt.days[d], "time": fmt_time(start), "text": t} for t in other]
            continue
        # case suivante de la même classe : c'est le même cours
        last = next((x for x in reversed(lessons) if x["day"] == tt.days[d] and x["found"] == found
                     and x["week"] == week and 0 <= start - x["end"] <= MAX_BREAK), None)
        if last:
            last["end"] = end
        else:
            lessons.append({"day": tt.days[d], "start": start, "end": end, "found": found, "week": week})
    return set(bounds), lessons, ignored


def import_files(ws: Workspace, files: list[tuple[str, bytes]]) -> ImportResult:
    """Lit tous les fichiers ; un fichier illisible n'empêche pas les autres. Un professeur déjà connu est remplacé."""
    ws = ws.model_copy(deep=True)
    known_levels = len(ws.levels)
    out = ImportResult(workspace=ws)
    spans: set[tuple[int, int]] = set()
    batch: set[str] = set()  # professeurs lus dans cet import
    for file_name, data in files:
        try:
            sheets = open_workbook(data).worksheets
        except TimetableError as exc:
            out.problems.append(FileProblem(file=file_name, message=str(exc)))
            continue
        for sheet in sheets:
            label = file_name if len(sheets) == 1 else f"{file_name} · {sheet.title}"
            try:
                bounds, lessons, ignored = _read_sheet(sheet, [lv.name for lv in ws.levels])
            except TimetableError as exc:
                if len(sheets) == 1 or sheet.max_row > 1:  # feuille vide d'un classeur : rien à signaler
                    out.problems.append(FileProblem(file=label, message=str(exc)))
                continue
            name = _teacher_name(sheet, file_name, len(sheets) == 1)
            if not lessons:
                out.problems.append(FileProblem(file=label, message="Aucune classe trouvée dans cet emploi du temps."))
                out.ignored += [Ignored(teacher=name, **x) for x in ignored]
                continue
            if plain(name) in batch:  # deux fichiers sans nom distinct : deux professeurs
                n = 2
                while plain(f"{name} {n}") in batch:
                    n += 1
                name = f"{name} {n}"
            batch.add(plain(name))
            spans |= bounds
            out.ignored += [Ignored(teacher=name, **x) for x in ignored]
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

"""Modèles de données partagés entre l'API, le parseur Excel et le solveur."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, Field, model_validator

MAX_SOLUTIONS = 30  # au-delà, les variantes n'apportent plus rien à l'utilisateur

# L'année est découpée en 4 segments atomiques pour pouvoir combiner
# trimestres et semestres : le 2e trimestre est coupé en deux par la fin du
# 1er semestre.
Segment = Literal["Q1", "Q2", "Q3", "Q4"]
SEGMENTS: list[str] = ["Q1", "Q2", "Q3", "Q4"]
SEGMENT_LABELS = {
    "Q1": "Sept – Nov",
    "Q2": "Déc – Janv",
    "Q3": "Févr – Mars",
    "Q4": "Avr – Juin",
}

# « cycles » : 4 périodes, donc 4 activités dans l'année (une par segment)
Mode = Literal["trimestre", "semestre", "cycles"]
PERIODS: dict[str, list[str]] = {
    "T1": ["Q1"],
    "T2": ["Q2", "Q3"],
    "T3": ["Q4"],
    "S1": ["Q1", "Q2"],
    "S2": ["Q3", "Q4"],
    "P1": ["Q1"],
    "P2": ["Q2"],
    "P3": ["Q3"],
    "P4": ["Q4"],
}
MODE_PERIODS: dict[str, list[str]] = {
    "trimestre": ["T1", "T2", "T3"],
    "semestre": ["S1", "S2"],
    "cycles": ["P1", "P2", "P3", "P4"],
}
PERIOD_LABELS = {
    "T1": "1er trimestre",
    "T2": "2e trimestre",
    "T3": "3e trimestre",
    "S1": "1er semestre",
    "S2": "2e semestre",
    "P1": "1re période",
    "P2": "2e période",
    "P3": "3e période",
    "P4": "4e période",
}


class Camel(BaseModel):
    model_config = {"populate_by_name": True}


class TimeRow(Camel):
    label: str
    start: str = ""
    end: str = ""
    # durée du créneau en minutes (0 si les heures sont illisibles)
    minutes: int = 0


class Entry(Camel):
    level: str
    groups: int = 1


class Cell(Camel):
    day: int
    row: int
    row_span: int = Field(1, alias="rowSpan")
    closed: bool = False
    entries: list[Entry] = []

    @property
    def slot_id(self) -> str:
        return f"{self.day}-{self.row}"


class Timetable(Camel):
    days: list[str]
    rows: list[TimeRow]
    cells: list[Cell]
    file_name: str = Field("", alias="fileName")


class Level(Camel):
    id: str
    name: str
    mode: Mode = "trimestre"
    sport_ids: list[str] = Field(default_factory=list, alias="sportIds")
    # rythme : une liste par semaine du cycle (1 à 4 semaines), chaque semaine = durées des séances en minutes
    cycle: list[list[int]] = Field(default_factory=lambda: [[120]], min_length=1, max_length=4)
    # une activité différente à chaque séance de la semaine (sinon la même à toutes les séances)
    per_session: bool = Field(False, alias="perSession")


_CLASS = re.compile(r"(?:([3-6])\s*e|(1)\s*re|(2)\s*nde)\s*([a-z]\d?)", re.IGNORECASE)


def class_name(name: str) -> str:
    """« 6eD » s'écrit « 6D », comme au collège. Pareil pour « 1reA » et « 2ndeA »."""
    m = _CLASS.fullmatch(name.strip())
    return (m[1] or m[2] or m[3]) + m[4].upper() if m else name


class SchoolClass(Camel):
    """Une classe précise (6A). Ses séances sont dans les emplois du temps des professeurs ou, sans eux, placées par
    SportSplitter d'après le rythme du niveau."""

    id: str
    name: Annotated[str, AfterValidator(class_name)]
    level_id: str | None = Field(None, alias="levelId")


class Lesson(Camel):
    """Un cours d'EPS dans l'emploi du temps d'un professeur. Les heures sont absolues (minutes depuis minuit) :
    elles restent justes même si la grille commune change."""

    day: str
    start: int = Field(ge=0, le=1440)
    end: int = Field(ge=0, le=1440)
    class_ids: list[str] = Field(default_factory=list, alias="classIds")
    week: Literal["all", "A", "B"] = "all"


class Teacher(Camel):
    id: str
    name: str
    # lieux attribués au professeur (vide = tous)
    place_ids: list[str] = Field(default_factory=list, alias="placeIds")
    # sports en barrette que le professeur préfère faire seul avec sa classe (emplois du temps des profs)
    solo_sport_ids: list[str] = Field(default_factory=list, alias="soloSportIds")
    lessons: list[Lesson] = Field(default_factory=list)


class Sport(Camel):
    id: str
    name: str
    priority: bool = False
    barrette: bool = False
    # barrette entre niveaux : une 4e peut y aller avec une 3e (sinon, seulement avec une autre 4e)
    barrette_mixed: bool = Field(False, alias="barretteMixed")
    # faisable dehors même en hiver (course d'orientation, demi-fond)
    winter_ok: bool = Field(False, alias="winterOk")
    # par ordre de préférence : le premier dès qu'il est libre
    place_ids: list[str] = Field(default_factory=list, alias="placeIds")
    # horaires fixés : sport fait à un cours qui n'a plus de lieu libre pour celui-ci (vide = un autre du niveau)
    backup_id: str | None = Field(None, alias="backupId")
    # jour -> professeurs qui encadrent ce sport ce jour-là (jour absent ou vide = tous)
    teachers_by_day: dict[str, list[str]] = Field(default_factory=dict, alias="teachersByDay")


class Place(Camel):
    id: str
    name: str
    color: str = "#6366f1"
    outdoor: bool = False
    # classes (pas d'élèves) accueillies en même temps, tous sports confondus
    capacity: int = Field(1, ge=1)
    # slotId -> autre nombre de classes à cette heure-là
    capacities: dict[str, Annotated[int, Field(ge=1)]] = Field(default_factory=dict)
    # sport -> nombre de classes quand elles font ce sport ici (absent = comme le lieu)
    sport_capacity: dict[str, Annotated[int, Field(ge=1)]] = Field(default_factory=dict, alias="sportCapacity")
    # slotId -> segments où le lieu est disponible
    availability: dict[str, list[Segment]] = Field(default_factory=dict)
    # jour -> professeurs qui sont dans ce lieu ce jour-là (jour absent ou vide = tous)
    teachers_by_day: dict[str, list[str]] = Field(default_factory=dict, alias="teachersByDay")


class Settings(Camel):
    """Règles métier de l'algorithme, modifiables par un administrateur."""

    winter_segments: list[Segment] = Field(default_factory=lambda: ["Q2", "Q3"], alias="winterSegments")
    # soft : évité autant que possible, chaque écart est signalé ; hard : interdit ; off : ignoré
    winter_rule: Literal["soft", "hard", "off"] = Field("soft", alias="winterRule")
    priority_required: bool = Field(True, alias="priorityRequired")
    barrette_min_groups: int = Field(2, ge=2, alias="barretteMinGroups")
    # plusieurs séances d'un niveau dans la même semaine peuvent-elles tomber le même jour ?
    same_day_allowed: bool = Field(False, alias="sameDayAllowed")
    # interdit : une classe ne fait jamais deux fois le même sport dans l'année
    allow_repeat: bool = Field(False, alias="allowRepeat")
    # les anciens réglages allaient jusqu'à 5000 : ramenés au maximum réel
    max_solutions: Annotated[int, Field(ge=1), AfterValidator(lambda n: min(n, MAX_SOLUTIONS))] = Field(
        MAX_SOLUTIONS, alias="maxSolutions")
    time_limit: float = Field(20.0, gt=0, le=600, alias="timeLimit")


class Preferences(Camel):
    """Réglages de l'algorithme choisis par l'utilisateur (onglet Configuration)."""

    # sens de remplissage de la grille à privilégier
    fill_vertical: Literal["top", "bottom", "none"] = Field("top", alias="fillVertical")
    fill_horizontal: Literal["left", "right", "none"] = Field("left", alias="fillHorizontal")
    # l'établissement a-t-il cours le samedi ? (modèle Excel et grille)
    saturday: bool = False
    # auto : SportSplitter place les séances dans la grille ; fixed : les horaires viennent des
    # emplois du temps des professeurs, il ne reste qu'à choisir les sports et les lieux
    scheduling: Literal["auto", "fixed"] = "auto"


class Workspace(Camel):
    timetable: Timetable | None = None
    levels: list[Level] = Field(default_factory=list)
    sports: list[Sport] = Field(default_factory=list)
    places: list[Place] = Field(default_factory=list)
    teachers: list[Teacher] = Field(default_factory=list)
    classes: list[SchoolClass] = Field(default_factory=list)
    settings: Settings = Field(default_factory=Settings)
    preferences: Preferences = Field(default_factory=Preferences)

    @model_validator(mode="before")
    @classmethod
    def _older(cls, data: Any) -> Any:
        """Ancien réglage « classes en même temps » d'un niveau sans classes nommées : on crée ces classes."""
        if not isinstance(data, dict):
            return data
        pref = data.get("preferences")
        if isinstance(pref, dict) and pref.get("scheduling") == "fixed":
            return data  # les classes viennent des emplois du temps
        classes = list(data.get("classes") or [])
        named = {c.get("levelId") for c in classes if isinstance(c, dict)}
        for lv in data.get("levels") or []:
            count = lv.get("groups") if isinstance(lv, dict) and lv.get("id") not in named else None
            if isinstance(count, int) and count > 1:
                name = str(lv.get("name"))
                prefix = name if re.search(r"\d(e|nde|re)?$", name) else f"{name} "
                classes += [{"id": f"{lv['id']}-{i}", "name": f"{prefix}{chr(65 + i)}", "levelId": lv["id"]}
                            for i in range(min(count, 20))]
        return {**data, "classes": classes}


# ---------- Résultats ----------


class Placement(Camel):
    place_id: str = Field(alias="placeId")
    teacher_ids: list[str] = Field(default_factory=list, alias="teacherIds")


class Assignment(Camel):
    slot_id: str = Field(alias="slotId")
    level_id: str = Field(alias="levelId")
    class_id: str | None = Field(None, alias="classId")  # absent si le niveau n'a pas de classes nommées
    session: int = 0  # numéro de la séance dans sa semaine
    week: int = 0  # semaine du cycle du niveau (0 = A)
    day: int = 0
    row: int = 0
    span: int = 1  # nombre de lignes de la grille couvertes
    minutes: int = 0
    period: str
    sport_id: str = Field(alias="sportId")
    instead_of: str | None = Field(None, alias="insteadOf")  # sport de la période, quand ce cours fait exceptionnellement autre chose
    placements: list[Placement]


TargetType = Literal["level", "sport", "place", "timetable", "teacher"]


class Violation(Camel):
    rule: str
    message: str
    params: dict[str, str | int] = Field(default_factory=dict)
    level_id: str | None = Field(None, alias="levelId")
    period: str | None = None
    place_id: str | None = Field(None, alias="placeId")
    sport_id: str | None = Field(None, alias="sportId")


class Solution(Camel):
    index: int
    # classe (ou niveau, s'il n'a pas de classes nommées) -> période -> sports (un par séance si demandé)
    plan: dict[str, dict[str, list[str]]]
    weeks: int = 1  # longueur du cycle commun (PPCM des cycles des niveaux)
    fill_cost: int = Field(0, alias="fillCost")  # écart au sens de remplissage préféré (plus bas = mieux)
    assignments: list[Assignment]
    violations: list[Violation] = []


class Issue(Camel):
    severity: Literal["error", "warning"] = "error"
    code: str
    message: str
    target: str | None = None
    target_type: TargetType | None = Field(None, alias="targetType")
    params: dict[str, str | int] = Field(default_factory=dict)


class SolveResult(Camel):
    status: Literal["ok", "relaxed", "infeasible"]
    solutions: list[Solution] = []
    total_found: int = Field(0, alias="totalFound")
    truncated: bool = False
    issues: list[Issue] = []

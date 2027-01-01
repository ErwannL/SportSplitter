"""Professeurs : import de leurs emplois du temps, répartition des lieux et des sports, export."""

from __future__ import annotations

import io
import json
from collections import Counter

import pytest
from openpyxl import Workbook, load_workbook

from app import fixed, teachers_io
from app.debug import summary
from app.excel_io import export_solutions, parse_timetable, rows_of, sheet_name, teacher_template
from app.fixed import courses
from app.grid import day_index, day_key, lesson_rows
from app.schemas import (
    PERIODS,
    Assignment,
    Lesson,
    Level,
    Placement,
    SchoolClass,
    Settings,
    Solution,
    Teacher,
    Violation,
    Workspace,
)
from app.solver import solve
from app.validation import validate
from app.year_sheet import year_table

from .factories import ALL, classes, grid, level, place, slots, sport, workspace

DAYS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi"]
HOURS = [f"{h}h - {h + 1}h" for h in range(8, 18)]


def book(cells: dict, hours=HOURS, days=DAYS, head=None, title="Feuil1", wb=None, merge=()) -> Workbook:
    """Emploi du temps : ``cells`` = {(jour, ligne): texte}."""
    if wb is None:
        wb = Workbook()
        wb.remove(wb.active)
    sh = wb.create_sheet(title)
    if head:
        sh.append(head)
    sh.append(["Heures", *days])
    top = sh.max_row
    for r, h in enumerate(hours):
        sh.append([h, *[cells.get((d, r)) for d in range(len(days))]])
    for d, r, n in merge:
        sh.merge_cells(start_row=top + 1 + r, end_row=top + r + n, start_column=d + 2, end_column=d + 2)
    return wb


def data(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def codes(res):
    return {i.code for i in res.issues}


def two_hours(cls: str, *starts) -> dict:
    return {(d, r + k): cls for d, r in starts for k in range(2)}


# ------------------------------------------------------------------ lecture


@pytest.mark.parametrize(("text", "expected"), [
    ("6eA", ("6e", "A")), ("6ème A", ("6e", "A")), ("6°a", ("6e", "A")), ("6 A", ("6e", "A")), ("601", ("6e", "1")),
    ("5ème 2", ("5e", "2")), ("4e-B", ("4e", "B")), ("3e", ("3e", "")), ("2nde 4", ("2nde", "4")),
    ("1ère B", ("1re", "B")), ("Tle 3", ("Terminale", "3")), ("Terminale", ("Terminale", "")),
    ("Réunion", None), ("AS", None), ("8h30", None), ("12", None), ("500", ("5e", "0")),
])
def test_split_class(text, expected):
    got = teachers_io.split_class(text)
    assert (got or None) == expected or (text == "500" and got[0] == "5e")


def test_read_cell():
    read = teachers_io.read_cell
    assert read("6eA", []) == ([("6e", "6A")], "all", [])
    assert read("EPS\n6ème A", []) == ([("6e", "6A")], "all", [])
    assert read("6eA, 6eB", [])[0] == [("6e", "6A"), ("6e", "6B")]
    assert read("5eB sem. A", []) == ([("5e", "5B")], "A", [])
    assert read("5eB (semaine B)", [])[1] == "B"
    assert read("3e1", [])[0] == [("3e", "3e 1")]
    assert read("2nde 4", [])[0] == [("2nde", "2nde 4")]
    assert read("CM1 B", ["CM1", "CM"])[0] == [("CM1", "CM1 B")]
    assert read("Gymnase 6eA Dupont", []) == ([("6e", "6A")], "all", [])
    assert read("Réunion", []) == ([], "all", ["Réunion"])
    assert read("3e", [])[0] == [("3e", "3e")]


def test_days():
    assert day_index("Lundi") == 0 and day_index("ven.") == 4 and day_index("Wednesday") == 2
    assert day_index("Heures") is None and day_key("J1") == "j1" and day_key("MAR") == "Mardi"


# ------------------------------------------------------------------ import


def test_import_several_files_at_once():
    a = book({**two_hours("6eA", (0, 0), (3, 2)), (2, 5): "AS"}, head=["Professeur", "Mme Martin"])
    b = book({(0, 0): "5ème B", (1, 0): "x", (4, 8): "5eB sem A"}, merge=[(0, 0, 2)])
    res = teachers_io.import_files(Workspace(), [("a.xlsx", data(a)), ("EDT_Dupont (2).xlsx", data(b))])
    ws = res.workspace
    assert [t.name for t in ws.teachers] == ["Mme Martin", "Dupont"] and res.problems == []
    assert [(le.day, le.start, le.end) for le in ws.teachers[0].lessons] == [("Lundi", 480, 600), ("Jeudi", 600, 720)]
    assert [(le.day, le.start, le.end, le.week) for le in ws.teachers[1].lessons] == [
        ("Lundi", 480, 600, "all"), ("Vendredi", 960, 1020, "A")]
    assert [(x.teacher, x.text, x.day, x.time) for x in res.ignored] == [("Mme Martin", "AS", "Mercredi", "13h")]
    assert ws.preferences.scheduling == "fixed" and ws.preferences.saturday is False
    # niveaux créés avec les règles du collège
    lv = {x.name: x for x in ws.levels}
    assert lv["6e"].per_session and lv["6e"].mode == "trimestre"
    assert not lv["5e"].per_session and lv["5e"].mode == "cycles"
    assert [c.name for c in ws.classes] == ["5B", "6A"]
    assert ws.timetable.days == DAYS and len(ws.timetable.rows) == 10
    assert res.teachers[0].classes == ["6A"] and res.teachers[0].lessons == 2


def test_import_one_workbook_with_one_sheet_per_teacher():
    wb = book({(0, 0): "6A"}, title="Mme Martin")
    book({(0, 0): "6B"}, title="M. Petit", wb=wb)
    book({(0, 1): "6C"}, title="Feuil3", wb=wb)
    wb.create_sheet("vide")
    book({(1, 1): "Réunion"}, title="Rien", wb=wb)
    book({(1, 1): "6A"}, title="Faux", wb=wb, hours=["matin"])
    res = teachers_io.import_files(Workspace(), [("edt 2026.xlsx", data(wb))])
    assert [t.name for t in res.workspace.teachers] == ["Mme Martin", "M. Petit", "Professeur Feuil3"]
    assert [p.file for p in res.problems] == ["edt 2026.xlsx · Rien", "edt 2026.xlsx · Faux"]
    assert res.ignored[0].text == "Réunion"


def test_import_bad_file_does_not_stop_the_others_and_same_names_are_kept_apart():
    ok = data(book({(0, 0): "6A"}))
    res = teachers_io.import_files(Workspace(), [("x.xlsx", b"nope"), ("edt.xlsx", ok), ("edt (1).xlsx", ok),
                                                 ("edt (2).xlsx", ok)])
    assert [t.name for t in res.workspace.teachers] == ["Professeur", "Professeur 2", "Professeur 3"]
    assert [p.file for p in res.problems] == ["x.xlsx"]
    nothing = teachers_io.import_files(Workspace(), [("x.xlsx", b"nope")])
    assert nothing.workspace == Workspace()


def test_teacher_name_label_without_name_falls_back_to_file():
    res = teachers_io.import_files(Workspace(), [("Durand.xlsx", data(book({(0, 0): "6A"}, head=["Professeur :"])))])
    assert res.workspace.teachers[0].name == "Durand"


def test_reimport_replaces_the_teacher_and_keeps_settings():
    first = teachers_io.import_files(Workspace(), [("Durand.xlsx", data(book({(0, 0): "6A", (0, 1): "6B"})))])
    ws = first.workspace
    ws.teachers[0].place_ids = ["gym"]
    ws.levels[0].sport_ids = ["foot"]
    ws.levels[0].name = "6ème"
    again = teachers_io.import_files(ws, [("durand.xlsx", data(book({(1, 0): "6A"})))]).workspace
    assert len(again.teachers) == 1 and again.teachers[0].place_ids == ["gym"]
    assert [le.day for le in again.teachers[0].lessons] == ["Mardi"]
    assert [c.name for c in again.classes] == ["6A"] and len(again.levels) == 1  # 6B n'est plus utilisée
    assert ws.teachers[0].lessons[0].day == "Lundi"  # l'espace d'origine n'est pas modifié


def test_import_into_an_existing_grid_keeps_places_and_closed_cells():
    tt = grid(days=2, minutes=[60, 60, 60], closed={(0, 0), (1, 0)}, spans={(1, 0): 2})  # 8h-11h
    tt.days = ["Lundi", "Mardi"]
    ws = workspace(tt, [level("6e", ["foot"])], [], [
        place("gym", slots(tt)), place("pool", {"0-1": ["Q1"]}), place("never", {})])
    wb = book({(0, 0): "6A", (0, 1): "6A", (2, 3): "6A"}, days=["Lundi", "Mardi", "Samedi"],
              hours=["8h - 8h30", "8h30 - 9h", "9h - 10h", "11h - 12h"])
    out = teachers_io.import_files(ws, [("Durand.xlsx", data(wb))]).workspace
    assert out.timetable.days == ["Lundi", "Mardi", "Samedi"] and out.preferences.saturday
    assert [(r.start, r.end) for r in out.timetable.rows] == [
        ("8h", "8h30"), ("8h30", "9h"), ("9h", "10h"), ("10h", "11h"), ("11h", "12h")]
    closed = {c.slot_id for c in out.timetable.cells if c.closed}
    assert closed == {"1-0", "1-1", "1-2"}  # lundi 8h est rouvert : le professeur y a cours
    gym, pool, never = out.places
    assert gym.availability["0-2"] == ALL and gym.availability["2-4"] == ALL  # libre partout : le reste
    assert pool.availability == {"0-2": ["Q1"]} and never.availability == {}


def test_break_between_rows_does_not_split_a_lesson_but_lunch_does():
    hours = ["8h - 8h55", "9h - 9h55", "10h10 - 11h05", "13h - 14h"]
    wb = book({(0, 1): "6A", (0, 2): "6A", (0, 3): "6A"}, hours=hours)
    ws = teachers_io.import_files(Workspace(), [("D.xlsx", data(wb))]).workspace
    assert [(le.start, le.end) for le in ws.teachers[0].lessons] == [(540, 665), (780, 840)]
    assert lesson_rows(ws.timetable, ws.teachers[0].lessons[0]) == (0, 1, 2, ["0-1", "0-2"])
    assert len(ws.timetable.rows) == 4  # pas de ligne pour les récréations


def test_import_api(client):
    ws = client.get("/api/workspace").json()
    files = [("files", ("A.xlsx", data(book({(0, 0): "6A"})))), ("files", ("B.xlsx", data(book({(0, 0): "5A"}))))]
    r = client.post("/api/teachers/import", files=files, data={"workspace": json.dumps(ws)})
    assert r.status_code == 200 and [t["name"] for t in r.json()["teachers"]] == ["A", "B"]
    assert client.get("/api/workspace").json()["teachers"] == []  # l'import n'enregistre rien lui-même
    bad = client.post("/api/teachers/import", files=files, data={"workspace": "{"})
    assert bad.status_code == 422
    t = client.get("/api/teachers/template")
    assert t.status_code == 200 and "profs" in t.headers["content-disposition"]


def test_template_can_be_imported_back():
    res = teachers_io.import_files(Workspace(), [("modele.xlsx", teacher_template())])
    assert [t.name for t in res.workspace.teachers] == ["Prof 1"]
    assert [c.name for c in res.workspace.classes] == ["5B", "6A"]


def test_grid_without_known_day_names_or_readable_times():
    tt = parse_timetable(data(book({}, days=["J1", "J2"])))
    assert tt.days == ["J1", "J2"]
    tt.rows[0].start = "?"  # ligne illisible : abandonnée, les autres gardent leurs cases
    ws = workspace(tt, [], [], [])
    out = teachers_io.import_files(ws, [("D.xlsx", data(book({(0, 1): "6A"})))]).workspace
    assert out.timetable.days == ["Lundi", "J1", "J2"] and len(out.timetable.rows) == 10


def test_new_levels_follow_the_school_order():
    ws = Workspace(levels=[level("Club", [])])
    out = teachers_io.import_files(ws, [("D.xlsx", data(book({(0, 0): "3A", (1, 0): "5A", (2, 0): "6A", (3, 0): "2nde 1"})))])
    assert [lv.name for lv in out.workspace.levels] == ["Club", "6e", "5e", "3e", "2nde"]


# ------------------------------------------------------------------ répartition


def college(priority=False, **settings) -> Workspace:
    """Cas réel : 5 professeurs, 14 classes, 2 séances de 2h par semaine et par classe."""
    names = [f"{n}e{s}" for n in (6, 5, 4, 3) for s in ("ABCD" if n > 4 else "ABC")]
    files = []
    for i in range(5):
        cells = {}
        for j, cls in enumerate(names[i::5]):
            cells |= two_hours(cls, (j, 0), (j, 6))
            cells[j, 0], cells[j, 1] = cls, cls
        files.append((f"Prof {'ABCDE'[i]}.xlsx", data(book(cells))))
    ws = teachers_io.import_files(Workspace(), files).workspace
    free = slots(ws.timetable)
    ws.places = [place("gymnase", free), place("salle", free), place("dojo", free), place("mur", free),
                 place("piscine", free), place("stade", free, outdoor=True, capacity=2)]
    ws.sports = [sport("badminton", ["gymnase", "salle"]), sport("natation", ["piscine"], priority=priority),
                 sport("judo", ["dojo"]), sport("escalade", ["mur"]), sport("course", ["stade"]),
                 sport("gym", ["dojo", "gymnase"]), sport("basket", ["gymnase", "stade", "salle"])]
    for lv in ws.levels:
        lv.sport_ids = [s.id for s in ws.sports]
    ws.settings = Settings(**{"maxSolutions": 3, "timeLimit": 20, "allowRepeat": True, **settings})
    return ws


def check(ws: Workspace, sol) -> None:
    """Vérifie un planning sans passer par le solveur."""
    levels = {lv.id: lv for lv in ws.levels}
    sports = {s.id: s for s in ws.sports}
    used: dict[tuple, set] = {}
    for a in sol.assignments:
        (pl,) = a.placements
        assert pl.place_id in sports[a.sport_id].place_ids
        for seg in PERIODS[a.period]:
            for r in range(a.row, a.row + a.span):
                used.setdefault((pl.place_id, a.week, a.day, r, seg), set()).add(pl.teacher_ids[0])
    for (pid, *_), who in used.items():
        assert len(who) <= next(p.capacity for p in ws.places if p.id == pid)
    for c in ws.classes:
        plan = sol.plan[c.id]
        lv = levels[c.level_id]
        flat = [s for chosen in plan.values() for s in chosen]
        assert len(flat) == len(set(flat)) == (6 if lv.name == "6e" else 4)  # 6 activités en 6e, 4 ailleurs
        for period, chosen in plan.items():
            done = [a.sport_id for a in sorted(sol.assignments, key=lambda a: a.session)
                    if a.class_id == c.id and a.period == period]
            assert done == (chosen if lv.per_session else chosen * 2)


def test_real_college_five_teachers():
    ws = college()
    res = solve(ws)
    assert res.status == "ok", [i.message for i in res.issues]
    assert len(res.solutions) == 3 and res.truncated
    for sol in res.solutions:
        check(ws, sol)
        # chaque cours garde son professeur
        assert Counter(a.placements[0].teacher_ids[0] for a in sol.assignments if a.period in ("T1", "P1")) == {
            t.id: len(t.lessons) for t in ws.teachers}


def test_priority_sport_that_cannot_fit_everywhere_is_explained():
    """5 classes en même temps, une seule piscine, 4 périodes : impossible que chacune nage."""
    res = solve(college(priority=True))
    assert res.status == "infeasible" and res.issues[0].code == "priority_overload"
    assert res.issues[0].params == {"sports": "Natation"} and "course_no_place" in codes(res)


def small(lessons: dict[str, list[Lesson]], names: dict[str, str], places, sports, lv=None, tt=None, **settings):
    """``lessons`` : professeur -> cours ; ``names`` : classe -> niveau."""
    tt = tt or grid(days=2, minutes=[60, 60])
    levels = lv or [level("6e", [s.id for s in sports], mode="semestre")]
    ws = workspace(tt, levels, sports, places, **settings)
    ws.teachers = [Teacher(id=t, name=t, lessons=ls) for t, ls in lessons.items()]
    ws.classes = [SchoolClass(id=c, name=c, levelId=lid) for c, lid in names.items()]
    ws.preferences.scheduling = "fixed"
    return ws


def at(*classes, day="J0", start=480, end=540, week="all") -> Lesson:
    return Lesson(day=day, start=start, end=end, classIds=list(classes), week=week)


FREE = ["0-0", "0-1", "1-0", "1-1"]


def test_teacher_places_are_respected():
    ws = small({"X": [at("a")], "Y": [at("b")]}, {"a": "6e", "b": "6e"}, [place("gym", FREE), place("salle", FREE)],
               [sport("s", ["gym", "salle"]), sport("t", ["gym", "salle"])])
    ws.teachers[0].place_ids = ["salle"]
    res = solve(ws)
    assert res.status == "ok"
    for sol in res.solutions:
        assert {(a.class_id, a.placements[0].place_id) for a in sol.assignments} == {("a", "salle"), ("b", "gym")}


def test_unavailable_places_are_not_used():
    ws = small({"X": [at("a")]}, {"a": "6e"}, [place("gym", FREE), place("ferme", {"0-0": ["Q1"]})],
               [sport("s", ["gym", "ferme"]), sport("t", ["gym"])])
    assert {a.placements[0].place_id for s in solve(ws).solutions for a in s.assignments} == {"gym"}


def test_no_free_place_names_the_blocked_lesson():
    ws = small({"X": [at("a")], "Y": [at("b")]}, {"a": "6e", "b": "6e"}, [place("gym", FREE)],
               [sport("s", ["gym"]), sport("t", ["gym"])])
    res = solve(ws)
    blocked = [i for i in res.issues if i.code == "course_no_place"]
    assert res.status == "infeasible" and len(blocked) == 2  # une des deux classes, aux deux semestres
    assert blocked[0].params["count"] == 2 and blocked[0].params["day"] == "J0"
    assert blocked[0].params["time"] == "8h00" and blocked[0].target in ("X", "Y")


def test_weeks_a_and_b_share_a_place():
    ws = small({"X": [at("a", week="A")], "Y": [at("b", week="B")]}, {"a": "6e", "b": "6e"}, [place("gym", FREE)],
               [sport("s", ["gym"]), sport("t", ["gym"])])
    res = solve(ws)
    assert res.status == "ok" and res.solutions[0].weeks == 2
    assert {(a.class_id, a.week) for a in res.solutions[0].assignments} == {("a", 0), ("b", 1)}
    wb = load_workbook(io.BytesIO(export_solutions(ws, res.solutions[:1])))
    assert [c.value for c in wb["Qui est où"][1]][:2] == ["Période", "Semaine"]


def test_two_classes_together_count_once_and_stay_together():
    ws = small({"X": [at("a", "b")]}, {"a": "6e", "b": "6e"}, [place("gym", FREE), place("salle", FREE)],
               [sport("s", ["gym", "salle"]), sport("t", ["gym", "salle"])])
    for sol in solve(ws).solutions:
        by = {(a.class_id, a.period): (a.sport_id, a.placements[0].place_id) for a in sol.assignments}
        assert all(by["a", p] == by["b", p] for p in ("S1", "S2"))


def test_two_teachers_for_the_same_class_stay_together():
    ws = small({"X": [at("a")], "Y": [at("a")]}, {"a": "6e"}, [place("gym", FREE), place("salle", FREE)],
               [sport("s", ["gym", "salle"]), sport("t", ["gym", "salle"])])
    res = solve(ws)
    assert res.status == "ok" and "teacher_overlap" in codes(res)
    for sol in res.solutions:
        assert len({a.placements[0].place_id for a in sol.assignments if a.period == "S1"}) == 1


def test_barrette_needs_two_classes_in_the_same_place():
    sports = [sport("s", ["gym"], barrette=True, priority=True), sport("t", ["salle", "cour"])]
    places = [place("gym", FREE, capacity=2), place("salle", FREE), place("cour", FREE)]
    ws = small({"X": [at("a")], "Y": [at("b")]}, {"a": "6e", "b": "6e"}, places, sports)
    res = solve(ws)
    assert res.status == "ok"
    for sol in res.solutions:
        assert sol.plan["a"] == sol.plan["b"] and ["s"] in sol.plan["a"].values()
    # les horaires sont fixés : seule sur son créneau, elle fait le sport seule, même obligatoire
    ws.teachers[1].lessons = [at("b", day="J1")]
    res = solve(ws)
    assert res.status == "ok" and all(["s"] in sol.plan[c].values() for sol in res.solutions for c in "ab")
    # assez de monde et de place, mais le lieu n'est jamais libre à leurs heures
    ws.teachers[1].lessons = [at("b")]
    ws.places[0].availability = {"1-0": list(ALL)}
    assert "sport_unusable" in codes(solve(ws))
    # lieu trop petit pour réunir deux classes : c'est cette raison qui est donnée
    ws.places[0].capacity = 1
    res = solve(ws)
    assert "barrette_capacity" in codes(res) and "sport_unusable" not in codes(res)


def test_barrette_partner_must_be_able_to_do_the_sport_too():
    """« b » a cours avec « a », mais son autre cours est sans partenaire : la barrette n'est imposée à aucune."""
    sports = [sport("s", ["gym"], barrette=True), sport("t", ["salle", "cour"])]
    ws = small({"X": [at("a")], "Y": [at("b"), at("b", day="J1")]}, {"a": "6e", "b": "6e"},
               [place("gym", FREE, capacity=2), place("salle", FREE), place("cour", FREE)], sports)
    ws.sports[0].priority = True
    res = solve(ws)
    assert res.status == "ok" and res.issues == []
    assert all(["s"] in sol.plan[c].values() for sol in res.solutions for c in "ab")
    # mais à l'heure qu'ils ont en commun, ils y vont ensemble
    assert all(sol.plan["a"] == sol.plan["b"] for sol in res.solutions)


def test_same_level_in_one_place():
    """Le nombre de classes du lieu décide, même pour deux classes du même niveau."""
    def ws(**more):
        return small({"X": [at("a")], "Y": [at("b")]}, {"a": "6e", "b": "6e"}, [place("gym", FREE, **more)],
                     [sport("s", ["gym"]), sport("t", ["gym"])])
    assert solve(ws(capacity=2)).status == "ok"
    assert "course_no_place" in codes(solve(ws(capacity=1)))
    assert "course_no_place" in codes(solve(ws(capacity=2, capacities={"0-0": 1})))
    # « s » se fait à une classe à la fois : les deux classes doivent se rabattre sur « t »
    again = solve(ws(capacity=2, sportCapacity={"s": 1}))
    assert again.status == "relaxed" and {v.rule for v in again.solutions[0].violations} == {"sport_again"}
    ok = ws(capacity=2, sportCapacity={"s": 1})
    ok.sports.append(sport("u", ["gym"]))
    ok.levels[0].sport_ids.append("u")
    for sol in solve(ok).solutions:
        assert all("s" not in sids for plan in sol.plan.values() for sids in plan.values())


def test_a_class_repeats_a_sport_when_the_other_places_are_full():
    places = [place("gym", FREE, capacity=2), place("pool", {"0-0": ["Q1", "Q2"]})]
    ws = small({"X": [at("a")], "Y": [at("b")]}, {"a": "6e", "b": "6e"}, places, [sport("s", ["gym"]), sport("t", ["pool"])])
    res = solve(ws)
    assert res.status == "relaxed" and [v.rule for v in res.solutions[0].violations] == ["sport_again"]
    assert "« S »" in res.solutions[0].violations[0].message
    ws.settings.allow_repeat = False
    assert "course_no_place" in codes(solve(ws))


def test_winter_rules():
    def ws(rule):
        return small({"X": [at("a")]}, {"a": "6e"}, [place("stade", FREE, outdoor=True)],
                     [sport("s", ["stade"]), sport("t", ["stade"])], winterRule=rule)
    soft = solve(ws("soft"))
    assert soft.status == "relaxed" and soft.solutions[0].violations[0].rule == "winter_outdoor"
    assert solve(ws("off")).status == "ok"
    assert "class_no_sport" in codes(solve(ws("hard")))
    for rule in ("soft", "hard"):  # un seul des deux sports va dehors en hiver : il prend cette place
        one = ws(rule)
        one.sports[1].winter_ok = True
        found = solve(one)
        assert [v.rule for v in found.solutions[0].violations] == (["winter_outdoor"] if rule == "soft" else [])
        assert "dehors en hiver" in summary(one)


def test_first_place_of_the_list_when_it_is_free():
    def ws(order):
        return small({"X": [at("a")], "Y": [at("b")]}, {"a": "6e", "b": "6e"}, [place("gym", FREE), place("salle", FREE)],
                     [sport("s", order), sport("t", order)], maxSolutions=6)
    for order in (["gym", "salle"], ["salle", "gym"]):
        for sol in solve(ws(order)).solutions:  # toutes les variantes : une classe dans le 1, l'autre dans le 2
            for period in ("S1", "S2"):
                assert sorted(x.placements[0].place_id for x in sol.assignments if x.period == period) == ["gym", "salle"]
        alone = ws(order)
        alone.teachers.pop()
        assert {x.placements[0].place_id for sol in solve(alone).solutions for x in sol.assignments} == {order[0]}


def test_not_enough_sports_repeats_or_refuses():
    lv = [Level(id="6e", name="6e", mode="semestre", sportIds=["s", "gone"], perSession=True, cycle=[[60]])]
    args = ({"X": [at("a"), at("a", day="J1")]}, {"a": "6e"}, [place("gym", FREE)], [sport("s", ["gym", "gone"])], lv)
    res = solve(small(*args))
    assert res.status == "ok" and "few_sports" in codes(res)
    assert res.solutions[0].plan["a"] == {"S1": ["s", "s"], "S2": ["s", "s"]}
    assert solve(small(*args, allowRepeat=False)).status == "infeasible"


def test_priority_rules():
    sports = [sport("p", ["gym"], priority=True), sport("q", ["gym"]), sport("r", ["gym"])]
    base = ({"X": [at("a")]}, {"a": "6e"}, [place("gym", FREE)], sports)
    for required in (True, False):
        res = solve(small(*base, priorityRequired=required))
        assert all(["p"] in s.plan["a"].values() for s in res.solutions)
    too_many = [sport(x, ["gym"], priority=True) for x in "pqr"]
    assert "too_many_priority" in codes(solve(small(*base[:3], too_many)))


def test_time_limit_without_any_solution(monkeypatch):
    from ortools.sat.python import cp_model
    monkeypatch.setattr(cp_model.CpSolver, "solve", lambda *_: cp_model.UNKNOWN)
    ws = small({"X": [at("a")]}, {"a": "6e"}, [place("gym", FREE)], [sport("s", ["gym"]), sport("t", ["gym"])])
    assert "too_long" in codes(solve(ws))


def test_validation_of_teachers():
    ws = small({"X": []}, {"a": "6e"}, [place("gym", FREE)], [sport("s", ["gym"])])
    assert {i.code for i in validate(ws)} >= {"no_teacher_lesson"}
    ws.teachers += [Teacher(id="Y", name="Y", lessons=[at("a", start=490), at("b", day="J9"), at("gone")])]
    ws.classes.append(SchoolClass(id="b", name="b", levelId=None))
    ws.levels.append(level("vide", [], cycle=[[]]))  # niveau sans classe : ignoré
    got = [i.code for i in validate(ws)]
    assert sorted(set(got)) == ["class_no_level", "lesson_off_grid", "teacher_no_lesson"]
    assert got.count("lesson_off_grid") == 2
    assert lesson_rows(None, at("a")) is None
    assert [q.cls.id for q in courses(ws)] == []


# ------------------------------------------------------------------ horaires placés par SportSplitter


def auto(teachers, n_places=2, count=2, **settings) -> Workspace:
    tt = grid(days=1, minutes=[60])
    ids = [f"l{i}" for i in range(n_places)]
    ws = workspace(tt, [level("6e", ["s"], mode="semestre")], [sport("s", ids)],
                   [place(p, slots(tt)) for p in ids], **settings)
    ws.teachers = teachers
    return classes(ws, "6e", count)


def test_auto_assigns_a_teacher_to_each_class_in_their_place():
    ws = auto([Teacher(id="X", name="X", placeIds=["l1"]), Teacher(id="Y", name="Y")])
    res = solve(ws)
    assert res.status == "ok"
    for sol in res.solutions:
        for a in sol.assignments:
            assert (a.placements[0].place_id, a.placements[0].teacher_ids) in [("l0", ["Y"]), ("l1", ["X"])]


def test_auto_not_enough_teachers():
    res = solve(auto([Teacher(id="X", name="X")]))
    assert res.status == "infeasible" and codes(res) == {"not_enough_teachers"}
    # même le lieu sans professeur attitré est refusé
    both = [Teacher(id="X", name="X", placeIds=["l1"]), Teacher(id="Y", name="Y", placeIds=["l1"])]
    assert codes(solve(auto(both))) == {"not_enough_teachers"}


def test_auto_reports_a_class_without_teacher():
    """Le nombre de professeurs suffit lieu par lieu, mais pas pour cette combinaison de lieux."""
    from app.schemas import Assignment, Placement, Solution
    from app.teachers import assign_all
    ws = auto([Teacher(id="X", name="X", placeIds=["l0", "l1"]), Teacher(id="Y", name="Y", placeIds=["l2"])], 3)
    a = Assignment(slotId="0-0", levelId="6e", period="S1", sportId="s", minutes=60,
                   placements=[Placement(placeId="l0"), Placement(placeId="l1")])
    sol = Solution(index=0, plan={}, assignments=[a])
    assign_all(ws, [sol])
    assert [v.rule for v in sol.violations] == ["no_teacher"]
    assert sorted(len(p.teacher_ids) for p in a.placements) == [0, 1]


def test_auto_place_overloaded_with_teachers():
    ws = auto([Teacher(id="X", name="X"), Teacher(id="Y", name="Y")], count=0, n_places=1)
    ws.levels.append(level("5e", ["s"], mode="semestre"))
    assert codes(solve(ws)) == {"place_overloaded"}


def test_auto_one_activity_per_session():
    tt = grid(days=2, minutes=[60])
    lv = Level(id="6e", name="6e", mode="trimestre", sportIds=list("abcdef"), perSession=True, cycle=[[60, 60]])
    ws = workspace(tt, [lv], [sport(s, ["gym"]) for s in "abcdef"], [place("gym", slots(tt))])
    res = solve(ws)
    assert res.status == "ok"
    for sol in res.solutions:
        assert sorted(s for chosen in sol.plan["6e"].values() for s in chosen) == list("abcdef")
        for a in sol.assignments:
            assert a.sport_id == sol.plan["6e"][a.period][a.session]
    # moins de sports que de séances : on répète
    lv.sport_ids = ["a"]
    assert solve(ws).solutions[0].plan["6e"]["T1"] == ["a", "a"]


def test_auto_solutions_with_the_same_places_share_the_teachers():
    tt = grid(days=1, minutes=[60])
    ws = workspace(tt, [level("6e", ["s", "t"], mode="semestre")], [sport("s", ["gym"]), sport("t", ["gym"])],
                   [place("gym", slots(tt))])
    ws.teachers = [Teacher(id="X", name="X")]
    res = solve(ws)
    assert len(res.solutions) == 2 and all(a.placements[0].teacher_ids == ["X"] for s in res.solutions
                                           for a in s.assignments)


# ------------------------------------------------------------------ export et diagnostic


def test_export_says_who_is_where():
    ws = small({"M/Mme [X]": [at("a")], "": [at("b", day="J1")]}, {"a": "6e", "b": "6e"}, [place("gym", FREE)],
               [sport("s", ["gym"]), sport("t", ["gym"])])
    sol = solve(ws).solutions[0]
    wb = load_workbook(io.BytesIO(export_solutions(ws, [sol])))
    assert wb.sheetnames[:3] == ["Toute l'année", "Récapitulatif", "Qui est où"] and wb.sheetnames[-2:] == ["M Mme  X", "Prof"]
    rows = list(wb["Qui est où"].iter_rows(values_only=True))
    assert rows[0] == ("Période", "Jour", "Heure", "Professeur", "Classe", "Sport", "Lieu")
    assert rows[1][:5] == ("Sept - Nov", "J0", "8h00 - 9h00", "M/Mme [X]", "a") and rows[1][6] == "Gym"
    mine = [c for row in wb["M Mme  X"].iter_rows(values_only=True) for c in row if c and "Gym" in str(c)]
    assert {"S\nGym", "T\nGym"} <= set(mine)  # le sport et le lieu
    assert "M/Mme [X]" in str([c.value for row in wb["Sept - Nov"].iter_rows() for c in row])
    assert wb["Récapitulatif"]["A1"].value == "Classe" and wb["Récapitulatif"]["A2"].value == "a"
    assert sheet_name(wb, "prof") == "prof 2" and sheet_name(wb, "qui est où") == "qui est où 2"


def test_export_auto_without_a_teacher_says_so():
    ws = auto([Teacher(id="X", name="Xavier"), Teacher(id="Y", name="Yann")])
    sol = solve(ws).solutions[0]
    sol.assignments[0].placements[0].teacher_ids = []
    wb = load_workbook(io.BytesIO(export_solutions(ws, [sol])))
    who = {row[3] for row in wb["Qui est où"].iter_rows(min_row=2, values_only=True)}
    assert "à désigner" in who and who & {"Xavier", "Yann"}


def test_debug_summary_lists_teachers():
    ws = small({"X": [at("a", "zz", week="A"), at("a", day="J1")], "Y": []}, {"a": "6e"}, [place("gym", FREE)], [])
    ws.teachers[0].place_ids = ["gym", "nope"]
    ws.levels[0].per_session = True
    text = summary(ws)
    assert "X [X] : lieux Gym, <lieu supprimé nope>" in text and "Y [Y] : lieux tous" in text
    assert "      classes : a\n" in text
    assert "J0 8h-9h a + <classe supprimée zz> (semaine A)" in text and "une activité par séance" in text


# ---------------------------------------------------------------- plusieurs professeurs sur la même feuille


def sheet_file(fill) -> bytes:
    wb = Workbook()
    fill(wb.active)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def by_teacher(out):
    names = {c.id: c.name for c in out.workspace.classes}
    return {t.name: [(le.day, le.start // 60, le.end // 60, le.week, [names[c] for c in le.class_ids]) for le in t.lessons]
            for t in out.workspace.teachers}


def team_columns(sh):
    """Même présentation qu'un vrai fichier : chaque jour sur plusieurs colonnes, noms répétés à chaque créneau."""
    grid = {"A1": "HEURES", "B1": "LUNDI", "D1": "MARDI", "A3": "8h\n\n10h", "A6": "10h\n\n12h", "A10": "13h45\n\n15h15\n15h45",
            "B2": "ALICE", "C2": "BOB", "D2": "ALICE", "E2": "CHLOE", "B3": "6B", "C3": "5F/5E", "D3": "/3C", "E3": "6E",
            "B6": "ALICE", "C6": "BOB", "E6": "BOB", "B7": "3A/3E", "C7": "4D/", "E7": "5A\n5B",
            "C8": "Pause\nmidi", "B9": "6A", "B10": "CHLOE", "E10": "COMPETITIONS\nUNSS", "D10": "ALICE", "B11": "6A", "D11": "4A, 4B",
            "C12": "UNSS", "A13": "16H45", "C13": "ATELIER", "B14": "5C", "C16": "3E= SECTION ATHLE"}
    for cell, value in grid.items():
        sh[cell] = value
    for area in ("A1:A2", "B1:C1", "D1:E1", "A3:A5", "A6:A8", "A10:A12", "A13:A14", "D11:E11"):
        sh.merge_cells(area)


def test_one_column_per_teacher_in_each_day():
    out = teachers_io.import_files(Workspace(), [("EDT.xlsx", sheet_file(team_columns))])
    assert out.problems == []
    assert by_teacher(out) == {
        "ALICE": [("Lundi", 8, 10, "all", ["6B"]), ("Lundi", 10, 12, "A", ["3A"]), ("Lundi", 10, 12, "B", ["3E"]),
                  ("Mardi", 8, 10, "B", ["3C"]), ("Mardi", 13, 15, "all", ["4A", "4B"])],
        "BOB": [("Lundi", 8, 10, "A", ["5F"]), ("Lundi", 8, 10, "B", ["5E"]), ("Lundi", 10, 12, "A", ["4D"]),
                ("Mardi", 10, 12, "all", ["5A", "5B"]), ("Mardi", 13, 15, "all", ["4A", "4B"])],
        "CHLOE": [("Lundi", 13, 15, "all", ["6A"]), ("Mardi", 8, 10, "all", ["6E"])],
    }
    assert [r.label for r in out.workspace.timetable.rows] == ["8h – 10h", "10h – 12h", "13h45 – 15h45"]
    # rien n'est perdu en silence : une classe sans heure est signalée comme les autres textes
    assert [(x.day, x.time, x.text) for x in out.ignored] == [
        ("LUNDI", "10h", "Pause midi"), ("LUNDI", "", "6A"), ("MARDI", "13h45", "COMPETITIONS UNSS"), ("LUNDI", "13h45", "UNSS"), ("LUNDI", "16H45", "ATELIER"),
        ("LUNDI", "16H45", "5C"), ("LUNDI", "", "3E= SECTION ATHLE")]


def test_teacher_columns_with_names_only_once_and_plain_hours():
    def fill(sh):
        for row in (["Heures", "Lundi", None, "Mardi", None], [None, "Alice", "Bob", "Alice", "Bob"],
                    ["8h", "6A", "6B", None, "5A"], ["10h", None, "5A", "6A", None], ["12h"]):
            sh.append(row)

    assert by_teacher(teachers_io.import_files(Workspace(), [("a.xlsx", sheet_file(fill))])) == {
        "Alice": [("Lundi", 8, 10, "all", ["6A"]), ("Mardi", 10, 12, "all", ["6A"])],
        "Bob": [("Lundi", 8, 10, "all", ["6B"]), ("Lundi", 10, 12, "all", ["5A"]), ("Mardi", 8, 10, "all", ["5A"])]}


def test_one_table_per_teacher_below_or_beside():
    def fill(sh):
        for row in (["Professeur : Alice"], ["Heures", "Lundi", "Mardi", None, "Bob"],
                    ["8h - 10h", "6A", None], ["10h - 12h", None, "6B"],
                    ["Emploi du temps de Chloé"], ["Heures", "Lundi", "Mardi"], ["8h - 10h", None, "5A"], [],
                    ["Dan", "Lundi", "Mardi"], ["8h - 10h", "4A", None], [],
                    ["Heures", "Lundi", "Mardi"], ["8h - 10h", "3A", None], [], ["Heures", "Lundi", "Mardi"]):
            sh.append(row)
        for r, row in enumerate((["Bob"], ["Heures", "Lundi", "Mardi"], ["8h - 9h", "5B", None], ["9h - 10h", None, "5B"]), 1):
            for c, v in enumerate(row, 5):
                sh.cell(r, c).value = v
        sh.merge_cells("F3:F4")

    out = teachers_io.import_files(Workspace(), [("a.xlsx", sheet_file(fill))])
    assert by_teacher(out) == {"Alice": [("Lundi", 8, 10, "all", ["6A"]), ("Mardi", 10, 12, "all", ["6B"])],
                               "Bob": [("Lundi", 8, 10, "all", ["5B"]), ("Mardi", 9, 10, "all", ["5B"])],
                               "Chloé": [("Mardi", 8, 10, "all", ["5A"])],
                               "Dan": [("Lundi", 8, 10, "all", ["4A"])],
                               "Professeur 5": [("Lundi", 8, 10, "all", ["3A"])]}
    assert out.problems == []  # le dernier tableau est vide : rien à signaler


def test_wide_days_without_teacher_names_stay_one_teacher():
    def fill(sh):
        for row in (["Heures", "Lundi", None, "Mardi", None], ["8h - 10h", "6A", None, "6B", None]):
            sh.append(row)

    assert list(by_teacher(teachers_io.import_files(Workspace(), [("EDT Alice.xlsx", sheet_file(fill))]))) == ["Alice"]


def test_slash_means_week_a_then_week_b():
    read = teachers_io.read_weeks
    a, b = [("5e", "5F")], [("5e", "5E")]
    assert read("5F/5E", [], True) == ([(a, "A"), (b, "B")], [])
    assert read("/5F", []) == ([(a, "B")], [])
    assert read("5F /", []) == ([(a, "A")], [])
    assert read("5F/5F", []) == ([(a, "all")], [])
    assert read("5F/Gymnase", []) == ([(a, "all")], ["Gymnase"])
    assert read("5F/5E sem. B", [], True) == ([(a + b, "B")], [])
    assert read("5A/5B/5C", [])[0][0][1] == "all"


def test_6e_is_a_class_when_classes_are_written_with_one_letter():
    assert teachers_io.split_class("6E", True) == teachers_io.split_class("6 e", True) == ("6e", "E")
    assert teachers_io.split_class("6E") == teachers_io.split_class("6ème", True) == ("6e", "")


def test_barrette_between_levels():
    """« x » (6e) et « y » (5e) ont cours en même temps : ensemble seulement si la barrette mélange les niveaux."""
    def run(mixed):
        ws = small({"X": [at("x")], "Y": [at("y")]}, {"x": "6e", "y": "5e"},
                   [place("gym", FREE, capacity=2), place("salle", FREE, capacity=2)],
                   [sport("s", ["gym"], barrette=True, mixed=mixed), sport("t", ["salle"])],
                   lv=[level(n, ["s", "t"], mode="semestre") for n in ("6e", "5e")])
        res = solve(ws)
        assert res.status == "ok"
        return {tuple(tuple(p for p, s in sol.plan[c].items() if s == ["s"]) for c in "xy") for sol in res.solutions}
    assert any(x != y for x, y in run(False))
    assert all(x == y and x for x, y in run(True))


def test_teacher_can_refuse_barrette():
    """« X » veut faire « s » seul avec sa classe : jamais avec « b », sans perdre le sport."""
    def run(solo, places):
        ws = small({"X": [at("a")], "Y": [at("b")]}, {"a": "6e", "b": "6e"}, places,
                   [sport("s", ["gym"], barrette=True, priority=True), sport("t", ["salle"], priority=True)])
        ws.teachers[0].solo_sport_ids = solo
        return solve(ws)
    places = [place("gym", FREE, capacity=2), place("salle", FREE, capacity=2)]
    assert all(sol.plan["a"] == sol.plan["b"] for sol in run([], places).solutions)
    res = run(["s"], places)
    assert res.status == "ok" and all(sol.plan["a"] != sol.plan["b"] for sol in res.solutions)
    # « s » n'est possible qu'au premier semestre : le refus rend tout impossible, et c'est dit
    res = run(["s"], [place("gym", {x: ["Q1", "Q2"] for x in FREE}, capacity=2), places[1]])
    assert res.status == "infeasible" and res.issues[0].code == "solo_overload"
    assert res.issues[0].params == {"teachers": "X", "sports": "S"}


@pytest.mark.parametrize("required", [True, False])
def test_priority_sport_comes_first_in_the_year(required):
    ws = small({"X": [at("a")], "Y": [at("b")]}, {"a": "6e", "b": "6e"}, [place("gym", FREE, capacity=2)],
               [sport("t", ["gym"]), sport("s", ["gym"], priority=True), sport("u", ["gym"])], priorityRequired=required)
    res = solve(ws)
    assert res.status == "ok" and len(res.solutions) > 1
    assert all(sol.plan[c]["S1"] == ["s"] for sol in res.solutions for c in "ab")


# ------------------------------------------------------------------ toute l'année sur une page


def _year_ws():
    """Deux profs, des 6e au trimestre et des 5e en 4 périodes, un lieu blanc dedans et un lieu foncé dehors."""
    ws = small({"Ada": [], "Bob": [], "Zoé": []}, {"a": "6e", "b": "6e", "c": "5e", "d": "5e"},
               [place("gym", ALL, color="#fff"), place("stade", ALL, outdoor=True, color="#102030")],
               [sport("s", ["gym"]), sport("t", ["stade"])],
               lv=[level("6e", ["s", "t"], mode="trimestre"), level("5e", ["s", "t"], mode="cycles"), level("4e", [], mode="semestre")],
               tt=grid(days=2, minutes=[60, 60, 60, 60]))
    return ws


def _put(cls, period, sport_id, teacher, week=0, day=0, row=0, span=1):
    return Assignment(slot_id=f"{day}-{row}", class_id=cls, level_id="6e" if cls in "ab" else "5e", session=0, period=period, week=week,
                      day=day, row=row, span=span, minutes=60, sport_id=sport_id,
                      placements=[Placement(place_id="gym" if sport_id == "s" else "stade", teacher_ids=[teacher])])


def test_year_on_one_page():
    ws = _year_ws()
    sol = Solution(index=0, plan={}, weeks=2, violations=[Violation(rule="custom", message="hors règle")], assignments=[
        # semaine A : deux classes en salle ; semaine B : une seule, dehors
        _put("a", "T1", "s", "Ada"), _put("b", "T1", "s", "Ada"), _put("a", "T1", "t", "Ada", week=1),
        _put("d", "P1", "t", "Bob", week=1),  # semaine B seulement
        _put("c", "P1", "s", "Ada", day=1), _put("c", "P1", "s", "Ada", day=1, week=1),  # toutes les semaines
        _put("d", "P4", "t", "Bob", row=2, span=2), _put("c", "P1", "s", "Ada", row=2)])  # Ada finit avant Bob
    lanes, blocks = year_table(ws, sol)
    assert lanes == [2, 1] and [start for start, _ in blocks] == [0, 2]
    for lang, title in (("fr", "Toute l'année"), ("en", "Whole year")):
        assert load_workbook(io.BytesIO(export_solutions(ws, [sol], lang))).sheetnames[0] == title
    sheet = load_workbook(io.BytesIO(export_solutions(ws, [sol])))["Toute l'année"]
    rows = [[c.value for c in row] for row in sheet.iter_rows(max_col=4)]
    assert rows[0] == ["Heures", "J0", None, "J1"] and rows[1][1:] == ["Ada", "Bob", "Ada"]
    assert rows[2][1:] == ["a + b/a", "/d", "c"] and rows[3][1:] == ["S/\nT", "/T", "S"]
    assert rows[8][1].startswith("c/\n(") and rows[8][2] == "d/"  # l'heure de fin est écrite quand elle diffère
    assert rows[9][1:3] == ["S/", None] and rows[12][1:3] == [None, "T/"]  # 1re et 4e période
    assert sheet["B4"].fill.fill_type == "linear"  # deux lieux : deux couleurs
    rich = load_workbook(io.BytesIO(export_solutions(ws, [sol])), rich_text=True)["Toute l'année"]["B4"].value
    assert [(b.font.color.rgb[-6:], b.text.strip()) for b in rich] == [("000000", "S/"), ("FFFFFF", "T")]  # chacun lisible sur sa couleur
    book_ = load_workbook(io.BytesIO(export_solutions(ws, [sol])))
    autumn, winter = book_["Sept - Nov"], book_["Déc - Janv"]
    assert autumn["A1"].value == "Sept - Nov" and [c.value for c in autumn[4]][1:4] == ["A : S\nGym\nB : T\nStade", "B : T\nStade", "S\nGym"]
    assert winter.max_row == 1  # rien à cette période
    assert [c.value for c in book_["Bob"][1]][:2] == ["Heures", "J0"] and book_["Bob"]["B4"].value == "B : T\nStade"
    assert sheet["D4"].fill.fgColor.rgb.endswith("FFFFFF") and sheet["D4"].font.color.rgb.endswith("000000")
    assert sheet["C4"].fill.fgColor.rgb.endswith("102030") and sheet["C4"].font.color.rgb.endswith("FFFFFF")
    assert book_["Bob"].page_setup.orientation == "portrait"
    assert sheet.page_setup.orientation == "landscape" and sheet.sheet_properties.pageSetUpPr.fitToPage
    legend = {str(c.value) for row in sheet.iter_rows(min_row=14) for c in row if c.value}
    assert {"Gym", "Stade (dehors)", "Lignes 6e", "Lignes 5e", "x/y : semaine A / semaine B", "2 = T2 : Déc - Mars", "4 = P4 : Avr - Juin"} <= legend


def test_year_with_several_solutions_shows_broken_rules():
    ws = _year_ws()
    known = {"level": "6e", "place": "Stade", "period": "T2"}
    broken = [Violation(rule="custom", message="hors règle"), Violation(rule="winter_outdoor", message="m", params=known)]
    one = Solution(index=0, plan={}, violations=broken, assignments=[_put("a", "T1", "s", "Ada", day=1)])  # rien le premier jour
    wb = load_workbook(io.BytesIO(export_solutions(ws, [one, one.model_copy(update={"index": 1, "violations": []})])))
    assert wb.sheetnames == ["Solution 1", "Solution 2"] and wb["Solution 1"]["B1"].value == "J1"
    first, second = ([c.value for c in wb[n]["A"] if c.value] for n in wb.sheetnames)
    assert "hors règle" in first and len(first) == len(second) + 3


def test_year_keeps_each_teacher_in_the_same_column():
    ws = _year_ws()
    sol = Solution(index=0, plan={}, violations=[], assignments=[
        _put("a", "T1", "s", "Ada"), _put("d", "P1", "t", "Bob", row=1), _put("a", "T1", "s", "Ada", row=2), _put("d", "P1", "t", "Bob", row=2)])
    lanes, blocks = year_table(ws, sol)
    assert lanes == [2, 0]
    # les deux avaient la première colonne : la première de la liste la garde
    assert [{lane: t for (_, lane), (t, _) in cells.items()} for _, cells in blocks] == [{0: "Ada"}, {0: "Bob"}, {0: "Ada", 1: "Bob"}]


def test_class_names_are_short():
    names = {"6eD": "6D", "6e e": "6E", "3 eB": "3B", "1reA": "1A", "2nde b": "2B", "6e": "6e", "6E": "6E", "1re": "1re",
             "6e 1": "6e 1", "Terminale A": "Terminale A"}
    assert {n: SchoolClass(id="x", name=n).name for n in names} == names
    assert teachers_io.split_class("2B") == ("2nde", "B") and teachers_io.split_class("1A") == ("1re", "A")
    # des classes déjà à lettres : « 6E » est la 6E, pas tout le niveau
    ws = teachers_io.import_files(Workspace(), [("A.xlsx", data(book({(0, 0): "6eE"})))]).workspace
    again = teachers_io.import_files(ws, [("A.xlsx", data(book({(0, 0): "6E"})))]).workspace
    assert [c.name for c in again.classes] == ["6E"] and again.classes[0].id == ws.classes[0].id


def test_never_twice_the_same_sport_and_what_to_change():
    assert Settings().allow_repeat is False
    # trois classes à la fois, une seule peut faire « s » : sur deux semestres, il manque une place
    def ws(s_max=1, t_max=2, **must):
        return small({"X": [at("a")], "Y": [at("b")], "Z": [at("c")]}, {"a": "6e", "b": "6e", "c": "6e"},
                     [place("gym", FREE, capacity=2, sportCapacity={"s": s_max}), place("salle", FREE, capacity=2, sportCapacity={"t": t_max}),
                      place("dojo", FREE)],
                     [sport("s", ["gym"], **must), sport("t", ["salle", "gone"], **must), sport("u", ["dojo"], **must)],
                     lv=[level("6e", ["s", "t"], mode="semestre")], allowRepeat=False)

    def ideas(w):
        res = solve(w)
        assert res.status == "infeasible"
        return {(i.code, i.params["sport"], i.params.get("count")) for i in res.issues if i.code.startswith("way_")}
    assert ideas(ws()) == {("way_room", "S", 2), ("way_sport", "U", None)}
    assert solve(ws(s_max=2)).status == "ok"
    assert ideas(ws(priority=True)) == {("way_room", "S", 2)}  # trois sports obligatoires pour deux semestres : non
    assert ("way_room", "S", 2) not in ideas(ws(t_max=1))  # un seul de ces changements ne suffit pas


def test_ideas_stop_when_time_is_up_or_after_three(monkeypatch):
    many = [sport(x, [f"p{x}"]) for x in "uvwx"]
    ws = small({"X": [at("a")], "Y": [at("b")], "Z": [at("c")]}, {"a": "6e", "b": "6e", "c": "6e"},
               [place("gym", FREE), place("salle", FREE), *[place(f"p{x}", FREE) for x in "uvwx"]],
               [sport("s", ["gym"]), sport("t", ["salle"]), *many],
               lv=[level("6e", ["s", "t"], mode="semestre")], allowRepeat=False)
    assert sum(i.code == "way_sport" for i in solve(ws).issues) == 3
    monkeypatch.setattr(fixed, "_ways", lambda ws, model, solver, real=fixed._ways: real(
        ws.model_copy(update={"settings": ws.settings.model_copy(update={"time_limit": -1})}), model, solver))
    assert not any(i.code == "way_sport" for i in solve(ws).issues)


def test_pairing_is_written_and_impossible_ones_are_named():
    s, t = sport("s", ["gym"], barrette=True), sport("t", ["gym"])
    ws = small({"X": [at("a")], "Y": [at("b")], "Z": [at("c", start=540, end=600)]}, {"a": "6e", "b": "6e", "c": "6e"},
               [place("gym", FREE, capacity=2)], [s, t], allowRepeat=False)
    res = solve(ws)
    assert [i.params["classes"] for i in res.issues if i.code == "barrette_never"] == ["c"]
    shown = [str(v) for r in load_workbook(io.BytesIO(export_solutions(ws, res.solutions[:1]))).worksheets[0].iter_rows(values_only=True)
             for v in r if v and "avec" in str(v)]
    assert sorted(shown) == ["S\navec a", "S\navec b"]


def test_a_lesson_without_any_place_does_another_sport_of_its_level():
    # trois classes, deux sports, une place par sport : chacune croise les deux autres, un cours par semestre est de
    # trop. Les horaires ne bougent pas : ce seul cours fait l'autre sport de son niveau.
    ws = small({"X": [at("a"), at("a", day="J1")], "Y": [at("b"), at("b", start=540, end=600)],
                "Z": [at("c", start=540, end=600), at("c", day="J1")]}, {"a": "5e", "b": "5e", "c": "5e", **dict.fromkeys("defg", "4e")},
               [place("gym", FREE), place("salle", FREE), place("stade", FREE, capacity=4)],
               [sport("s", ["gym"]), sport("t", ["salle"]), sport("u", ["stade"]), sport("v", ["stade"])],
               lv=[level("5e", ["s", "t"], mode="semestre"), level("4e", ["u", "v"], mode="semestre")], allowRepeat=False)
    assert solve(ws).status == "infeasible"  # un cours sur six : trop pour une exception, les données sont à revoir
    ws.teachers += [Teacher(id=c, name=c, lessons=[at(c, day=d, start=h, end=h + 60) for d in ("J0", "J1") for h in (480, 540)])
                    for c in "defg"]
    res = solve(ws)
    assert res.status == "relaxed"
    for sol in res.solutions:
        odd = [a for a in sol.assignments if a.instead_of]
        assert sorted(a.period for a in odd) == ["S1", "S2"]
        assert all({a.sport_id, a.instead_of} == {"s", "t"} for a in odd)
        said = [v for v in sol.violations if v.rule == "other_sport"]
        assert len(said) == len(odd) and said[0].message.startswith("* «")
        assert all(sorted(x for p in by.values() for x in p) in (["s", "t"], ["u", "v"]) for by in sol.plan.values())
    first = res.solutions[0]
    assert any(x["sport"].endswith(" *") for seg in ("Q1", "Q3") for x in rows_of(ws, first, seg))
    table = [c for _, cells in year_table(ws, first)[1] for _, c in cells.values()]
    assert sum(line[0].endswith(" *") for c in table for line in c.lines.values()) == 2


@pytest.mark.parametrize(("backup", "barrette", "expected"), [
    ("w", False, {("s", "w"), ("t", "w")}),  # le sport choisi, même s'il n'est pas au programme du niveau
    ("w", True, {("s", "t"), ("t", "s")}),  # une barrette ne dépanne pas une classe seule
    ("gone", False, {("s", "t"), ("t", "s")}),
])
def test_the_chosen_sport_replaces_the_one_without_room(backup, barrette, expected):
    ws = small({"X": [at("a"), at("a", day="J1")], "Y": [at("b"), at("b", start=540, end=600)],
                "Z": [at("c", start=540, end=600), at("c", day="J1")],
                **{c: [at(c, day=d, start=h, end=h + 60) for d in ("J0", "J1") for h in (480, 540)] for c in "defg"}},
               {"a": "5e", "b": "5e", "c": "5e", **dict.fromkeys("defg", "4e")},
               [place("gym", FREE), place("salle", FREE), place("stade", FREE, capacity=4), place("annexe", FREE)],
               [sport("s", ["gym"], backupId=backup), sport("t", ["salle"], backupId=backup), sport("u", ["stade"]),
                sport("v", ["stade"]), sport("w", ["annexe"], barrette=barrette)],
               lv=[level("5e", ["s", "t"], mode="semestre"), level("4e", ["u", "v"], mode="semestre")], allowRepeat=False)
    res = solve(ws)
    assert res.status == "relaxed"
    for sol in res.solutions:
        odd = {(a.instead_of, a.sport_id) for a in sol.assignments if a.instead_of}
        assert odd and odd <= expected
        assert {v.sport_id for v in sol.violations if v.rule == "other_sport"} == {x for x, _ in odd}
        assert all(sorted(x for p in by.values() for x in p) in (["s", "t"], ["u", "v"]) for by in sol.plan.values())

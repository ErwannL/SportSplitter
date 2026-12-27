"""Classes réelles par niveau, professeur choisi par jour, quarts d'heure."""

from __future__ import annotations

from collections import Counter

import pytest
from ortools.sat.python import cp_model
from pydantic import ValidationError

from app import solver as solver_mod
from app.excel_io import export_solutions, parse_timetable, template_workbook
from app.schemas import Lesson, SchoolClass, Teacher, Workspace
from app.solver import solve
from app.teachers import allowed_teachers, assign_all
from app.validation import validate

from .factories import grid, level, place, slots, sport, workspace

JOURS = ["Lundi", "Mardi", "Mercredi"]


def codes(issues):
    return {i.code for i in issues}


def school(count: int, days=3, minutes=None, places=None, sports=None, teachers=0, mode="semestre",
           **settings) -> Workspace:
    tt = grid(days=days, minutes=minutes or [60, 60])
    tt.days = JOURS[:days]
    ws = workspace(tt, [level("L", ["s", "r"], mode=mode, name="6e")],
                   sports or [sport("s", ["gym"]), sport("r", ["gym", "stade"])],
                   places or [place("gym", slots(tt), capacity=2), place("stade", slots(tt), capacity=2)], **settings)
    ws.classes = [SchoolClass(id=f"c{i}", name=f"6e{chr(65 + i)}", levelId="L") for i in range(count)]
    ws.teachers = [Teacher(id=f"t{i}", name=f"Prof {i}") for i in range(teachers)]
    return ws


def check(ws: Workspace, sol) -> None:
    """Capacité des lieux et ubiquité, vérifiées à la main."""
    load, busy = Counter(), Counter()
    for a in sol.assignments:
        (pl,) = a.placements
        for seg in solver_mod.PERIODS[a.period]:
            for r in range(a.row, a.row + a.span):
                load[pl.place_id, a.week, a.day, r, seg] += 1
                for t in pl.teacher_ids:
                    busy[t, a.week, a.day, r, seg] += 1
    caps = {p.id: p.capacity for p in ws.places}
    assert all(n <= caps[key[0]] for key, n in load.items())
    assert all(n == 1 for n in busy.values())


def test_each_class_gets_its_own_schedule():
    ws = school(5)
    res = solve(ws)
    assert res.status == "ok"
    for sol in res.solutions:
        check(ws, sol)
        assert set(sol.plan) == {f"c{i}" for i in range(5)}
        assert {(a.level_id, a.class_id) for a in sol.assignments} == {("L", f"c{i}") for i in range(5)}
        assert all(sorted(x for v in plan.values() for x in v) == ["r", "s"] for plan in sol.plan.values())


def test_levels_without_classes_still_work_next_to_the_others():
    ws = school(2)
    ws.levels.append(level("M", ["r"], mode="semestre", name="5e"))
    (best, *_) = solve(ws).solutions
    assert set(best.plan) == {"c0", "c1", "M"}
    data = export_solutions(ws, [best])
    assert data[:2] == b"PK"


def test_warnings_name_the_level_once_and_violations_name_the_classes():
    places = [place("stade", ["0-0", "0-1", "1-0", "1-1"], outdoor=True)]
    ws = school(3, days=2, places=places, sports=[sport("s", ["stade"]), sport("r", ["stade"], barrette=True)])
    res = solve(ws)
    assert res.status == "relaxed" and [i.code for i in res.issues].count("barrette_capacity") == 1
    assert next(i for i in res.issues if i.code == "barrette_capacity").target == "r"
    v = res.solutions[0].violations[0]
    assert v.level_id == "L" and v.params["level"] in {"6eA", "6eB", "6eC"} and v.params["level"] in v.message


def test_too_small_a_place_is_explained():
    pool = place("piscine", {"0-0": ["Q1", "Q2"], "0-1": ["Q1", "Q2"]})
    ws = school(4, places=[pool, place("gym", [f"{d}-{r}" for d in range(3) for r in range(2)], capacity=4)],
                sports=[sport("s", ["piscine"]), sport("r", ["gym"])])
    res = solve(ws)
    # 2 classes sur 4 iront à la piscine ; les autres refont leur autre sport, et le planning le dit
    (shared,) = [i for i in res.issues if i.code == "sport_shared"]
    assert res.status == "relaxed" and (shared.params["count"], shared.params["need"], shared.target) == (2, 4, "s")
    for sol in res.solutions:
        check(ws, sol)
        assert sum(["s"] in plan.values() for plan in sol.plan.values()) == 2
        assert [v.rule for v in sol.violations] == ["sport_again"] * 2
    # répétition interdite : impossible
    ws.settings.allow_repeat = False
    (bad,) = [i for i in solve(ws).issues if i.severity == "error"]
    assert (bad.code, bad.params["count"], bad.params["need"], bad.target) == ("sport_too_small", 2, 4, "s")
    ws.settings.allow_repeat = True
    # un 3e sport : la piscine n'est plus obligatoire pour tout le monde
    ws.sports.append(sport("x", ["gym"]))
    ws.levels[0].sport_ids.append("x")
    assert solve(ws).status == "ok"
    # sauf si elle est prioritaire
    ws.sports[0].priority = True
    assert "sport_too_small" in codes(solve(ws).issues)
    # un seul professeur pour deux places de piscine : c'est lui qui limite
    ws.sports[0].priority, pool.capacity = False, 2
    ws.levels[0].sport_ids = ["s", "r"]
    assert solve(ws).status == "ok"
    ws.teachers = [Teacher(id=f"t{i}", name=f"P{i}") for i in range(4)]
    ws.sports[0].teachers_by_day = {"Lundi": ["t0"]}
    assert "sport_shared" in codes(solve(ws).issues)


def test_optional_priority_is_only_preferred_when_the_place_is_small():
    pool = place("piscine", {"0-0": ["Q1", "Q2"], "0-1": ["Q1", "Q2"]})
    ws = school(3, places=[pool, place("gym", [f"{d}-{r}" for d in range(3) for r in range(2)], capacity=4)],
                sports=[sport("s", ["piscine"], priority=True), sport("r", ["gym"])], priorityRequired=False)
    res = solve(ws)
    assert res.status == "relaxed" and sum(["s"] in p.values() for p in res.solutions[0].plan.values()) == 2
    # l'autre sport est obligatoire : tout le monde en fait, même ceux qui le refont
    ws.sports[0].priority, ws.sports[1].priority, ws.settings.priority_required = False, True, True
    res = solve(ws)
    assert res.status == "relaxed" and all(["r"] in p.values() for p in res.solutions[0].plan.values())


# ------------------------------------------------------------- classes à la fois : lieu, sport, heure

def at_once(ws, sol, sid=None):
    """Nombre maximal de classes en même temps, par (lieu, heure)."""
    load = Counter((a.placements[0].place_id, a.day, a.row, a.period) for a in sol.assignments
                   if sid in (None, a.sport_id))
    out = Counter()
    for (pid, _, row, _), n in load.items():
        out[pid, row] = max(out[pid, row], n)
    return out


def tight(count, **more):
    """Un seul jour, deux heures, un seul lieu : tout le monde doit s'y serrer."""
    ws = school(count, days=1, places=[place("gym", ["0-0", "0-1"], **more)], sports=[sport("s", ["gym"]), sport("r", ["gym"])])
    ws.preferences.fill_vertical = "none"
    return ws


def test_a_place_takes_a_different_number_of_classes_by_hour():
    ws = tight(3, capacity=2, capacities={"0-1": 1})
    res = solve(ws)
    assert res.status == "ok"
    for sol in res.solutions:
        assert at_once(ws, sol) == {("gym", 0): 2, ("gym", 1): 1}
    ws = tight(4, capacity=2, capacities={"0-1": 1})
    (full,) = [i for i in solve(ws).issues if i.severity == "error"]
    assert full.code == "place_overloaded" and full.params["capacity"] in (1, 2)


def test_a_place_takes_a_different_number_of_classes_by_sport():
    # 2 heures x 2 semestres : quand « s » prend tout le gymnase, 3 classes n'y tiennent plus
    ws = tight(3, capacity=2, sportCapacity={"s": 1})
    ws.levels[0].sport_ids = ["s"]
    (full,) = [i for i in solve(ws).issues if i.severity == "error"]
    assert (full.code, full.params["capacity"]) == ("place_overloaded", 1)
    ws = tight(2, capacity=2, sportCapacity={"s": 1, "r": 9})
    res = solve(ws)
    assert res.status == "ok"
    for sol in res.solutions:
        assert max(at_once(ws, sol, "s").values()) == 1
        # une classe en badminton : personne d'autre dans le gymnase
        busy = {(a.row, a.period) for a in sol.assignments if a.sport_id == "s"}
        assert not busy & {(a.row, a.period) for a in sol.assignments if a.sport_id == "r"}


def test_paired_classes_are_always_together():
    ws = school(4, days=2, sports=[sport("s", ["gym"], barrette=True), sport("r", ["gym", "stade"])], teachers=4)
    res = solve(ws)
    assert res.status == "ok"
    for sol in res.solutions:
        check(ws, sol)
        groups = Counter((a.day, a.row, a.period) for a in sol.assignments if a.sport_id == "s")
        assert groups and min(groups.values()) >= 2
    # 3 classes, 2 par lieu : la 3e ne peut pas rester seule, elle refait un autre sport
    ws.classes = ws.classes[:3]
    odd = solve(ws)
    assert odd.status == "relaxed" and "sport_shared" in codes(odd.issues)
    assert [v.rule for v in odd.solutions[0].violations] == ["sport_again"]
    # une seule classe : la barrette est ignorée et c'est dit
    ws.classes = ws.classes[:1]
    assert "barrette_single" in codes(solve(ws).issues)


def test_the_old_setting_becomes_named_classes():
    raw = {"levels": [{"id": "a", "name": "6e", "groups": 2}, {"id": "b", "name": "Terminale", "groups": 2},
                      {"id": "c", "name": "5e", "groups": 3}, {"id": "d", "name": "4e"}],
           "classes": [{"id": "x", "name": "5eA", "levelId": "c"}], "settings": {"maxSolutions": 200}}
    ws = Workspace(**raw)
    assert [c.name for c in ws.classes] == ["5eA", "6eA", "6eB", "Terminale A", "Terminale B"]
    assert ws.settings.max_solutions == 30 and len(raw["classes"]) == 1
    assert len(Workspace(**{**raw, "preferences": {"scheduling": "fixed"}}).classes) == 1
    with pytest.raises(ValidationError):
        Workspace.model_validate("pas un espace de travail")


def test_classes_left_out_or_named_twice_are_reported():
    ws = school(3)
    ws.classes[1].name = "6eA"
    assert next(i for i in validate(ws) if i.code == "duplicate_class").params["classes"] == "6eA"
    ws.preferences.scheduling = "fixed"
    ws.teachers = [Teacher(id="t", name="T", lessons=[Lesson(day="Lundi", start=480, end=540, classIds=["c0"])])]
    assert next(i for i in validate(ws) if i.code == "class_no_lesson").params["classes"] == "6eA, 6eC"


# ------------------------------------------------------------- professeur par jour

def test_a_teacher_chosen_for_a_day():
    ws = school(4, teachers=3, maxSolutions=4)
    ws.sports[0].teachers_by_day = {"lundi": ["t0"], "Mardi": ["t1", "parti"], "Mercredi": []}
    res = solve(ws)
    assert res.status == "ok"
    for sol in res.solutions:
        check(ws, sol)
        for a in sol.assignments:
            (tid,) = a.placements[0].teacher_ids
            if a.sport_id == "s" and a.day < 2:
                assert tid == ["t0", "t1"][a.day]


def test_who_may_teach():
    ws = school(1, teachers=3)
    s, gym = ws.sports[0], ws.places[0]
    ws.teachers[2].place_ids = ["stade"]
    assert allowed_teachers(ws, s, gym, 0) == {"t0", "t1"}
    s.teachers_by_day = {"Lundi": ["t2", "t0"]}  # un choix explicite passe avant les lieux attribués
    assert allowed_teachers(ws, s, gym, 0) == {"t0", "t2"}
    gym.teachers_by_day = {"Lundi": ["t0"]}
    assert allowed_teachers(ws, s, gym, 0) == {"t0"}
    assert allowed_teachers(ws, s, gym, 1) == {"t0", "t1"}


def test_contradictory_choices_block_the_day():
    ws = school(1, days=1, teachers=2)
    ws.levels[0].sport_ids = ["s"]
    ws.sports[0].teachers_by_day = {"Lundi": ["t0"]}
    ws.places[0].teachers_by_day = {"Lundi": ["t1"]}
    assert "level_blocked" in codes(solve(ws).issues)


def test_many_different_rights_at_once():
    """Beaucoup de groupes de professeurs différents : le nombre de règles reste borné."""
    ws = school(2, teachers=9, days=1, sports=[sport("s", ["gym"]), sport("r", ["stade"])])
    names = [f"x{i}" for i in range(8)]
    ws.sports += [sport(n, ["gym", "stade"]) for n in names]
    for i, sp in enumerate(ws.sports):
        sp.teachers_by_day = {"Lundi": [f"t{i % 9}", f"t{(i + 1) % 9}"]}
    ws.levels[0].sport_ids += names
    res = solve(ws)
    assert res.status == "ok"
    check(ws, res.solutions[0])


def test_teacher_timetables_respect_the_chosen_day():
    ws = school(2, days=2)
    ws.preferences.scheduling = "fixed"
    ws.levels[0].sport_ids = ["s", "r", "x"]
    ws.sports.append(sport("x", ["stade"]))
    ws.teachers = [Teacher(id=f"t{i}", name=f"P{i}", lessons=[
        Lesson(day="Lundi", start=480 + 60 * i, end=540 + 60 * i, classIds=[f"c{i}"])]) for i in range(2)]
    ws.sports[0].teachers_by_day = {"Lundi": ["t0"]}
    res = solve(ws)
    assert res.status == "ok"
    who = {a.placements[0].teacher_ids[0] for sol in res.solutions for a in sol.assignments if a.sport_id == "s"}
    assert who == {"t0"}
    assert "sport_unusable" in codes(res.issues)


# ------------------------------------------------------------- quarts d'heure

def test_quarter_hours():
    tt = parse_timetable(template_workbook(step=15))
    assert len(tt.rows) == 40 and {r.minutes for r in tt.rows} == {15}
    ws = school(3)
    ws.timetable = tt
    ws.levels[0].cycle = [[75, 105]]
    for p in ws.places:
        p.availability = {s: ["Q1", "Q2", "Q3", "Q4"] for s in slots(tt)}
    res = solve(ws)
    assert res.status == "ok"
    check(ws, res.solutions[0])
    assert {a.minutes for a in res.solutions[0].assignments} == {75, 105}


def test_quarter_hour_rows_of_any_length():
    ws = school(1, minutes=[45, 30, 15])  # 8h - 8h45 - 9h15 - 9h30
    ws.levels[0].cycle = [[75]]
    assert solve(ws).solutions[0].assignments[0].span == 2


def test_template_api(client):
    assert len(parse_timetable(client.get("/api/timetable/template?quarters=true").content).rows) == 40


# ------------------------------------------------------------- avertissements et limites de temps

def test_suspicious_values_are_reported():
    ws = school(0)
    ws.places[0].capacity = 24
    ws.levels[0].cycle = [[240], []]
    found = {i.code: i for i in validate(ws)}
    assert found["capacity_high"].params["count"] == 24
    assert found["session_long"].params["half"] == "2h"
    ws.preferences.scheduling = "fixed"
    assert "session_long" not in codes(validate(ws))


def test_no_better_filling_keeps_the_first_plan_and_no_variant_stops(monkeypatch):
    run, calls = solver_mod._run, []

    def first_only(*args, **kwargs):
        calls.append(1)
        return run(*args, **kwargs) if len(calls) == 1 else None

    monkeypatch.setattr(solver_mod, "_run", first_only)
    res = solve(school(2))
    assert res.total_found == 1 and not res.truncated


def test_without_proof_no_level_is_accused(monkeypatch):
    ws = school(3, days=1, minutes=[60], places=[place("gym", ["0-0"]), place("stade", ["0-0"])],
                sports=[sport("s", ["gym"]), sport("r", ["stade"])], teachers=1)
    monkeypatch.setattr(solver_mod, "_crowded", lambda *_: {})
    assert "not_enough_teachers" not in codes(solve(ws).issues)
    monkeypatch.setattr(cp_model.CpSolver, "solve", lambda *_: cp_model.UNKNOWN)
    assert solver_mod._possible(ws, 0) is None


def test_a_result_that_may_be_improved_says_so(monkeypatch):
    ws = school(2, places=[place("stade", ["0-0", "1-0", "2-0"], outdoor=True, capacity=2)],
                sports=[sport("s", ["stade"]), sport("r", ["stade"])])
    assert "maybe_better" not in codes(solve(ws).issues)
    monkeypatch.setattr(cp_model.CpSolver, "best_objective_bound", 0.0)
    assert "maybe_better" in codes(solve(ws).issues)


def test_running_out_of_time_is_not_called_impossible(monkeypatch):
    monkeypatch.setattr(solver_mod, "_optimum", lambda *_: None)
    found = codes(solve(school(2)).issues)
    assert "too_long" in found and "no_solution" not in found


def test_sessions_start_when_something_opens_or_after_another_session():
    ws = school(1, days=1, minutes=[30] * 8, places=[place("gym", [f"0-{r}" for r in range(8)]),
                                                     place("stade", ["0-3", "0-4", "0-5"])])
    starts = lambda: sorted({c.row for q in solver_mod.sessions(ws) for c in q.candidates})
    assert starts() == [0, 2, 3, 4, 5, 6]  # 8h, 9h, 10h, 11h, et à partir de 9h30 (ouverture du stade)
    ws.preferences.fill_vertical = "bottom"
    assert starts() == [0, 2, 4, 6]  # dernière heure d'abord ; le stade ferme à 11h, une heure pleine


def test_teachers_are_assigned_even_without_calculation_time(monkeypatch):
    ws = school(4, teachers=2, maxSolutions=1)
    ws.sports[0].teachers_by_day = {"Lundi": ["t1"]}
    ws.preferences.fill_vertical = "none"
    sol = solve(ws).solutions[0]
    for a in sol.assignments:
        a.placements[0].teacher_ids = []
    sol.violations = []
    monkeypatch.setattr(cp_model.CpSolver, "solve", lambda *_: cp_model.UNKNOWN)
    assign_all(ws, [sol])
    check(ws, sol)
    assert not sol.violations and all(a.placements[0].teacher_ids for a in sol.assignments)

"""Messages métier : un code + des paramètres, traduits côté interface.

Le texte français sert de repli (export Excel, API brute).
"""

from __future__ import annotations

from .schemas import Issue, TargetType

FR: dict[str, str] = {
    "no_timetable": "Aucun emploi du temps importé.",
    "unknown_level": "Le niveau « {level} » de l'emploi du temps n'est pas configuré.",
    "level_unused": "Le niveau « {level} » n'apparaît pas dans l'emploi du temps.",
    "level_no_sport": "Le niveau « {level} » n'a aucun sport.",
    "sport_no_place": "Le sport « {sport} » n'a aucun lieu.",
    "place_never_available": "Le lieu « {place} » n'a aucun créneau de disponibilité.",
    "duplicate_level": "Le niveau « {level} » est défini plusieurs fois.",
    "too_many_priority": "« {level} » a {count} sports prioritaires pour seulement {periods} périodes.",
    "priority_impossible": ("Le sport prioritaire « {sport} » ne peut être placé à aucune période pour « {level} » : "
                            "aucun de ses lieux n'est disponible (avec un professeur) sur tous les créneaux de ce niveau."),
    "barrette_single": ("« {sport} » ne sera jamais programmé pour « {level} » : c'est une barrette (au moins {min} classes "
                        "ensemble) et ce niveau n'a que {count} classe(s)."),
    "sport_period_unavailable": ("« {sport} » ne peut pas être pratiqué par « {level} » au {period} : "
                                 "aucun lieu disponible sur tous ses créneaux."),
    "level_blocked": ("« {level} » : {count} période(s) sans aucun sport possible "
                      "(vérifiez les disponibilités des lieux)."),
    "not_enough_sports": "« {level} » a {count} sport(s) pour {periods} périodes et la répétition est désactivée.",
    "relaxed": "Aucun planning parfait : la meilleure solution a {count} écart(s) aux règles.",
    "winter_outdoor": "« {level} » est dehors ({place}) pendant l'hiver ({period}).",
    "duration_impossible": ("« {level} » a une séance de {duration} mais aucune suite de créneaux ouverts "
                            "de cette durée n'existe dans la grille."),
    "too_many_sessions": "« {level} » a {count} séances dans une semaine pour seulement {days} jours.",
    "level_alone_impossible": ("« {level} » ne peut pas être planifié, même seul : ses sports, leurs lieux et "
                               "leurs disponibilités ne permettent pas de couvrir toutes ses périodes."),
    "place_overloaded": ("« {place} » est demandé par trop de classes en même temps : {levels} le {day} à {time} "
                         "({segment}), alors qu'il n'accueille que {capacity} classe(s)."),
    "barrette_capacity": ("« {sport} » est en barrette pour « {level} », mais aucun de ses lieux n'accueille "
                          "{count} classes à la fois pour ce sport : le sport est ignoré pour ce niveau."),
    "no_level": "Aucun niveau n'est configuré.",
    "level_no_session": "Le niveau « {level} » n'a aucune séance dans son rythme.",
    "no_teacher_lesson": "Aucun professeur n'a de cours : importez les emplois du temps des professeurs.",
    "teacher_no_lesson": "« {teacher} » n'a aucun cours d'EPS.",
    "class_no_level": "La classe « {level} » n'a pas de niveau.",
    "lesson_off_grid": "Le cours de « {teacher} » le {day} à {time} est en dehors de la grille.",
    "teacher_overlap": ("« {level} » a plusieurs professeurs à la même heure ({teachers}, {day} à {time}) : "
        "ils seront ensemble."),
    "class_no_sport": ("« {level} » n'a aucun sport possible : aucun lieu de ses sports n'est disponible "
        "pendant ses cours."),
    "few_sports": "« {level} » n'a que {count} sport(s) possible(s) pour {periods} activités dans l'année.",
    "sport_unusable": "« {sport} » est ignoré pour {classes} ({level}) : aucun lieu possible pendant leurs cours.",
    "course_no_place": ("« {level} » avec {teacher} n'a aucun lieu libre le {day} à {time} ({period}) : "
        "{count} professeur(s) ont cours en même temps."),
    "not_enough_teachers": ("{count} professeur(s) ne suffisent pas pour encadrer toutes les classes en même "
        "temps dans leurs lieux."),
    "solo_overload": ("Trop de classes ont cours en même temps pour laisser une classe seule en {sports}, comme "
                      "demandé pour {teachers} : tout tiendrait en barrette."),
    "priority_overload": ("Trop de classes ont cours en même temps pour que chacune fasse {sports} dans l'année : "
                          "tout tiendrait si ce n'était pas obligatoire."),
    "one_lesson": ("Trop de classes ont besoin du même lieu en même temps. Tout tiendrait si un seul d"
                   "e ces cours était à une autre heure, ou faisait exceptionnellement un autre sport : {lessons}."),
    "exchange": "Pour que tout tienne, il suffit d'échanger deux cours de {teacher} : {first} et {second}.",
    "way_room": "Pour que tout tienne, il suffit d'accepter {count} classes en même temps en {sport} dans « {place} ».",
    "way_sport": "Pour que tout tienne, il suffit d'ajouter {sport} aux sports des {level}.",
    "barrette_never": ("« {sport} » : pas de barrette possible pour {classes}. Aucune autre classe qui peut en faire avec "
                       "elles n'a cours à la même heure."),
    "no_teacher": "Aucun professeur disponible pour « {level} » à « {place} » ({period}).",
    "sport_shared": ("« {sport} » : ses lieux ne peuvent recevoir que {count} classe(s) de « {level} » dans l'année, "
                     "sur {need}. Les autres referont un de leurs autres sports."),
    "sport_again": "« {level} » fait « {sport} » plusieurs fois : les lieux de ses autres sports sont pleins.",
    "duplicate_class": "Plusieurs classes portent le même nom : {classes}.",
    "class_no_lesson": "Aucun professeur n'a cours avec : {classes}. Ces classes ne sont pas dans le planning.",
    "maybe_better": "Le calcul s'est arrêté avant la fin : un planning avec moins d'écarts existe peut-être.",
    "too_long": "Le calcul n'a pas eu le temps de trouver un planning, mais rien ne prouve que c'est impossible.",
    "sport_too_small": ("« {sport} » : ses lieux ne peuvent recevoir que {count} classe(s) de « {level} » dans "
                        "l'année, alors que les {need} doivent en faire."),
    "capacity_high": ("« {place} » accueille {count} classes en même temps. Est-ce bien un nombre de classes, "
                      "et pas d'élèves ?"),
    "session_long": "« {level} » a une séance de {duration} d'affilée, le même jour.",
    "sports_left": ("« {level} » a {count} sports possibles mais seulement {periods} activité(s) dans l'année : "
                    "les autres ne seront pas programmés."),
    "row_no_duration": "Le créneau « {row} » n'a pas d'heure de début et de fin lisible.",
}

EN: dict[str, str] = {
    "no_timetable": "No timetable imported.",
    "unknown_level": "Level “{level}” from the timetable is not configured.",
    "level_unused": "Level “{level}” does not appear in the timetable.",
    "level_no_sport": "Level “{level}” has no sport.",
    "sport_no_place": "Sport “{sport}” has no place.",
    "place_never_available": "Place “{place}” is never available.",
    "duplicate_level": "Level “{level}” is defined more than once.",
    "too_many_priority": "“{level}” has {count} priority sports for only {periods} periods.",
    "priority_impossible": ("Priority sport “{sport}” cannot be placed in any period for “{level}”: "
                            "none of its places is available (with a teacher) on all of this level's slots."),
    "barrette_single": ("“{sport}” will never be scheduled for “{level}”: it is a paired sport (at least {min} classes "
                        "together) and this level has only {count} class(es)."),
    "sport_period_unavailable": ("“{sport}” cannot be done by “{level}” during the {period}: "
                                 "no place available on all its slots."),
    "level_blocked": "“{level}”: {count} period(s) with no possible sport (check place availability).",
    "not_enough_sports": "“{level}” has {count} sport(s) for {periods} periods and repetition is disabled.",
    "relaxed": "No perfect planning: the best solution breaks the rules {count} time(s).",
    "winter_outdoor": "“{level}” is outside ({place}) during winter ({period}).",
    "duration_impossible": ("“{level}” has a {duration} session but no run of open slots of that length "
                            "exists in the grid."),
    "too_many_sessions": "“{level}” has {count} sessions in one week for only {days} days.",
    "level_alone_impossible": ("“{level}” cannot be scheduled even on its own: its sports, their places and "
                               "their availability cannot cover all its periods."),
    "place_overloaded": ("“{place}” is needed by too many classes at once: {levels} on {day} at {time} "
                         "({segment}), but it only takes {capacity} class(es)."),
    "barrette_capacity": ("“{sport}” is paired for “{level}”, but none of its places takes {count} classes at "
                          "once: the sport is ignored for this level."),
    "no_level": "No level is set up.",
    "level_no_session": "Level “{level}” has no session in its rhythm.",
    "no_teacher_lesson": "No teacher has any lesson: import the teachers' timetables.",
    "teacher_no_lesson": "“{teacher}” has no PE lesson.",
    "class_no_level": "Class “{level}” has no level.",
    "lesson_off_grid": "The lesson of “{teacher}” on {day} at {time} is outside the grid.",
    "teacher_overlap": ("“{level}” has several teachers at the same time ({teachers}, {day} at {time}): they "
        "will be together."),
    "class_no_sport": "“{level}” has no possible sport: no place of its sports is available during its lessons.",
    "few_sports": "“{level}” only has {count} possible sport(s) for {periods} activities in the year.",
    "sport_unusable": "“{sport}” is ignored for {classes} ({level}): no possible place during their lessons.",
    "course_no_place": ("“{level}” with {teacher} has no free place on {day} at {time} ({period}): {count} "
        "teacher(s) have a lesson at the same time."),
    "not_enough_teachers": ("{count} teacher(s) are not enough to supervise all the classes at the same time in "
        "their places."),
    "solo_overload": ("Too many classes have lessons at the same time to leave a class alone for {sports}, as asked for {teachers}: everything "
                      "would fit if paired."),
    "priority_overload": ("Too many classes have lessons at the same time for each of them to do {sports} in the "
                          "year: everything would fit if it were not mandatory."),
    "one_lesson": ("Too many classes need the same place at the same time. Everything would fit if"
                   " just one of these lessons were at another hour, or exceptionally did another sport: {lessons}."),
    "exchange": "Everything fits if two lessons of {teacher} swap hours: {first} and {second}.",
    "way_room": "Everything fits if “{place}” takes {count} classes at once for {sport}.",
    "way_sport": "Everything fits if {sport} is added to the sports of {level}.",
    "barrette_never": ("“{sport}”: no pairing possible for {classes}. No other class that could join them has a lesson "
                       "at the same time."),
    "no_teacher": "No teacher available for “{level}” at “{place}” ({period}).",
    "sport_shared": ("“{sport}”: its places can only take {count} class(es) of “{level}” in the year, out of {need}. "
                     "The others will do one of their other sports again."),
    "sport_again": "“{level}” does “{sport}” several times: the places of its other sports are full.",
    "duplicate_class": "Several classes have the same name: {classes}.",
    "class_no_lesson": "No teacher has a lesson with: {classes}. These classes are not in the planning.",
    "maybe_better": "The calculation stopped before the end: a planning with fewer exceptions may exist.",
    "too_long": "The calculation ran out of time before finding a planning, but nothing proves it is impossible.",
    "sport_too_small": ("“{sport}”: its places can only take {count} class(es) of “{level}” in the year, but all "
                        "{need} must do it."),
    "capacity_high": "“{place}” takes {count} classes at once. Is that a number of classes, not of students?",
    "session_long": "“{level}” has one {duration} session in a row, on the same day.",
    "sports_left": ("“{level}” has {count} possible sports but only {periods} activities in the year: "
                    "the others will not be scheduled."),
    "row_no_duration": "Slot “{row}” has no readable start and end time.",
}

PERIODS_I18N = {
    "fr": {"T1": "1er trimestre", "T2": "2e trimestre", "T3": "3e trimestre", "S1": "1er semestre", "S2": "2e semestre",
           "P1": "1re période", "P2": "2e période", "P3": "3e période", "P4": "4e période"},
    "en": {"T1": "1st term", "T2": "2nd term", "T3": "3rd term", "S1": "1st semester", "S2": "2nd semester",
           "P1": "1st period", "P2": "2nd period", "P3": "3rd period", "P4": "4th period"},
}


def render(code: str, params: dict, lang: str = "fr") -> str:
    p = dict(params)
    if "period" in p:
        p["period"] = PERIODS_I18N[lang].get(str(p["period"]), p["period"])
    return (EN if lang == "en" else FR)[code].format(**p)


def issue(code: str, *, severity: str = "error", target: str | None = None,
          target_type: TargetType | None = None, **params) -> Issue:
    return Issue(severity=severity, code=code, message=render(code, params), target=target,
                 targetType=target_type, params=params)

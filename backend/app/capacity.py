"""Combien de classes un lieu accueille en même temps : cela dépend du lieu, du sport et de l'heure.

La piscine peut prendre 2 classes le mardi matin et une seule le jeudi ; un gymnase peut prendre 2 classes de danse mais
une seule de badminton. Une classe occupe donc une part du lieu : la moitié si son sport y tient à deux, tout si son
sport y est seul. La somme des parts ne dépasse jamais le lieu entier, même quand des sports différents se croisent.
"""

from __future__ import annotations

from collections.abc import Iterable
from math import lcm

from .schemas import Place, Workspace


def at(place: Place, slot: str) -> int:
    """Classes accueillies à cette heure-là, tous sports confondus."""
    return place.capacities.get(slot, place.capacity)


def limit(place: Place, sport_id: str, slot: str) -> int:
    """Classes accueillies à cette heure-là si elles font toutes ce sport."""
    return min(at(place, slot), place.sport_capacity.get(sport_id, at(place, slot)))


def least(place: Place, sport_id: str, slots: Iterable[str]) -> int:
    """La même chose sur toute une séance."""
    return min(limit(place, sport_id, s) for s in slots)


def whole(place: Place, slot: str) -> int:
    """Taille du lieu, choisie pour que la part de chaque sport (``whole / limit``) soit un nombre entier."""
    return lcm(at(place, slot), *(limit(place, sid, slot) for sid in place.sport_capacity))


def slot_ids(ws: Workspace) -> dict[tuple[int, int], str]:
    """(jour, ligne) -> cellule de la grille (une cellule fusionnée couvre plusieurs lignes)."""
    return {(c.day, r): c.slot_id for c in ws.timetable.cells  # type: ignore[union-attr]
            for r in range(c.row, c.row + c.row_span)}

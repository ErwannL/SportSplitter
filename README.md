# SportSplitter by Orqea

> Propulsé par [Orqea](https://orqea.dev) · Développé par [Erwann Laplante](https://github.com/ErwannL)

Génère automatiquement la répartition des sports d'EPS : quel professeur est où, avec quelle classe et quel sport, à chaque période, à partir des emplois du temps des professeurs (ou d'une grille vide de l'établissement).

## Démarrage rapide

```bash
cp .env.example .env   # puis remplissez les secrets (voir Docs/ORQEA_SSO.md)
make up                # docker compose : http://localhost:8090 (ports publiés sur 127.0.0.1)
```

Services : `frontend` (React, servi par nginx), `backend` (FastAPI + OR-Tools), `db` (PostgreSQL).

### Développement sans Docker

```bash
make install
make dev-backend   # http://localhost:8000 (SQLite local)
make dev-frontend  # http://localhost:5173
make test          # pytest + vitest
```

## Parcours

Deux façons de travailler, au choix dans **Profs** (« Qui fixe les horaires ? ») :

* **Emplois du temps des profs** : on dépose en une fois l'emploi du temps de chaque professeur, avec ses classes déjà dedans. Les cours ne bougent pas ; SportSplitter choisit le sport et le lieu de chaque classe, pour tous les professeurs en parallèle.
* **SportSplitter** : on donne une grille vide, SportSplitter place lui-même les séances puis y répartit les professeurs (jamais deux séances en même temps pour l'un d'eux).

Dans les deux cas, on peut **attribuer des lieux à un professeur** : il n'est alors placé que là.

1. **Planning** : import des emplois du temps des professeurs (autant de fichiers que voulu, d'un coup) ou d'une grille vide des créneaux. Avec une grille vide, cliquez sur une case pour l'ouvrir ou la fermer, et choisissez la **précision** (15 min, 30 min ou 1 h) : changer de précision garde les fermetures, les disponibilités et les cours.
2. **Classes** : niveaux libres (6e, Terminale, L1… ou n'importe quel nom), avec :
   * un **rythme** sur 1 à 4 semaines, par exemple 1h par semaine, 2×2h30, 2h puis 4h en alternance, ou 4×1h / 2×1h30 / rien ;
   * le **nombre de classes** (10 classes de 6e, 5 de 5e…), avec leurs noms : chacune a son propre planning ;
   * l'année en 3 trimestres, 2 semestres ou **4 périodes**, et les sports ;
   * **une activité différente par séance** (sinon, la même activité à toutes les séances de la semaine).

   Au collège, les règles habituelles sont déjà réglées : 6e par trimestre avec une activité par séance (6 dans l'année) ; 5e, 4e et 3e avec la même activité aux deux séances et 4 activités dans l'année. Avec les emplois du temps des profs, le rythme est remplacé par la liste des classes du niveau.
3. **Sports** : *prioritaire* (toujours placé, le plus tôt possible dans l'année), *barrette* (les classes d'un même niveau y vont ensemble ; avec les horaires des profs, une classe seule à ses heures y va seule ; choix *même niveau* ou *tous niveaux*, une 4e avec une 3e), lieux possibles et **prof par jour** (la natation : prof A le lundi, prof B le mercredi ; un jour vide reste ouvert à tous).
4. **Lieux** : couleur, extérieur ou non, prof par jour, et deux choses à peindre sur la grille :
   * **Quand est-il libre ?** Chaque case dit en toutes lettres quand le lieu est libre (Année, T1, T2, S1…) ;
   * **Combien de classes ?** Le nombre de classes (pas d'élèves) accueillies en même temps, heure par heure : la piscine peut en prendre 2 le mardi matin et une seule le jeudi.

   Chaque lieu a un nombre habituel, et une limite par sport : le gymnase prend 2 classes, mais une seule en badminton.
5. **Profs** : lieux attribués (aussi depuis la page Lieux), et cours de chacun, modifiables à la souris (une classe, ou plusieurs ensemble, toutes les semaines ou une sur deux).
6. Le bouton **Générer** se débloque quand tout est configuré.
7. L'algorithme place les séances (sauf si les horaires viennent des profs), choisit le sport de chaque période et le lieu de chaque séance. Il rend le meilleur planning puis des variantes vraiment différentes (30 au maximum). Si aucune n'existe, il propose les meilleurs compromis et indique la règle non respectée. Vous pouvez parcourir les solutions, semaine par semaine du cycle, puis télécharger la meilleure, celle affichée ou toutes (Excel).
8. Le résultat se filtre par professeur, classe ou lieu ; le tableau **Qui est où** donne jour, heure, professeur, classe, sport et lieu. L'Excel contient aussi une feuille « Qui est où » et une feuille par professeur. Quand les horaires viennent des profs, **Toute l'année** (à l'écran et en première feuille de l'Excel, une page A4 à imprimer) montre tout d'un coup : une colonne par prof, un bloc par heure, une ligne par période, la couleur du lieu, « 4F/4D » pour semaine A / semaine B. **Par période** et les feuilles par période et par professeur ont la même présentation, avec le nom du lieu en plus. Lieux → « Couleurs vives pour tous les lieux » remplace d'un clic les couleurs ternes. Sports → « Dehors, même en hiver » autorise un sport (course d'orientation, demi-fond) dehors toute l'année. Les lieux d'un sport sont numérotés : le 1 est pris dès qu'il est libre, sinon le 2, etc.

## Interface

* Thème clair / sombre, interface en français ou en anglais, menu latéral repliable.
* Un guide s'ouvre à la première visite (réouvrable via « Guide de démarrage ») et un bandeau en haut de chaque page indique la prochaine étape.
* Quand aucun planning n'est possible, chaque problème est un lien vers l'élément à corriger.
* Chaque lieu reçoit une couleur automatique, stable, vive et distincte des autres lieux.
* Sauvegarde automatique : chaque modification est enregistrée ; hors ligne, elle est gardée dans le navigateur.

## Administration

La page **Administration** permet de modifier les règles métier de l'algorithme (hiver souple, strict ou ignoré, sports prioritaires obligatoires, répétition des sports, taille minimale d'une barrette, nombre de solutions et temps de calcul).
Ces règles sont **globales** ; seul un utilisateur de rôle `admin` (rôle transmis par Orqea) peut les modifier.

## Connexion via Orqea

SportSplitter n'a ni inscription ni mot de passe : on y entre uniquement depuis [Orqea](https://orqea.dev), qui accorde l'accès personne par personne. Orqea redirige vers `/sso#sso=<jeton>` ; SportSplitter vérifie ce jeton (60 s, usage unique) et ouvre une session de 8 h. Sans session, l'application n'affiche que « Accès via Orqea ». Chaque utilisateur a son propre espace de travail.

Tout est décrit dans [`Docs/ORQEA_SSO.md`](Docs/ORQEA_SSO.md) : contrat du jeton, variables (`.env.example`), révocation (≤ 8 h), reprise de l'ancien espace (`SPORTSPLITTER_LEGACY_OWNER_SUB`), mode développement (`make dev-backend`, `make sso-url SUB=1 ROLE=admin`).

## Dump de diagnostic

Quand un planning ne sort pas comme prévu, avec l'application lancée :

```bash
SS_SESSION=<valeur du cookie ss_session> ./scripts/dump.sh   # cookie visible dans les outils du navigateur
DEV_SUB=1 ./scripts/dump.sh                                  # en développement (SPORTSPLITTER_DEV_LOGIN=1)
```

Le dump ne concerne que l'espace de l'utilisateur connecté. Le script télécharge `test/dumps/dump_AAAA-MM-JJ_HH-MM-SS.zip`, le commite et le pousse sur la branche courante. Le zip contient :

* `LISEZMOI.txt` : résumé lisible de la grille (cases ouvertes et fermées), des niveaux, des sports, des lieux et des réglages ;
* `erreurs.txt` et `avertissements.txt` : le résultat du calcul ;
* `donnees.json` et `resultat.json` : les données complètes et le résultat brut.

## Tests

`make test` lance pytest et vitest avec une couverture exigée de 100 %.

## Format Excel : emplois du temps des profs

Un fichier par professeur (son nom est celui du fichier, ou la case à droite de « Professeur »), ou un classeur avec une feuille par professeur. Même tableau que ci-dessous, avec la classe écrite dans chaque case où elle a EPS :

* `6A`, `6eA`, `6ème A`, `6°A` et `601` sont reconnus (écrits `6A` partout) ; `6A, 6B` = deux classes ensemble ; `5B sem. A` = une semaine sur deux ; `5F/5E` = 5F en semaine A et 5E en semaine B, `/5C` = 5C en semaine B seulement ;
* `6E` est la cinquième classe de 6ème (6E) dès que le fichier écrit ses classes `6A, 6B…` ;
* **plusieurs professeurs sur la même feuille** (`app/team_sheets.py`) : une colonne par professeur dans chaque jour, son nom au-dessus de ses classes, ou un tableau par professeur, les uns sous les autres ou côte à côte ;
* tout autre texte (`AS`, `Réunion`…) est ignoré et listé dans le bilan de l'import, comme les fichiers illisibles ;
* réimporter un professeur remplace ses cours ; la grille s'agrandit si un cours en dépasse.

Un modèle est téléchargeable dans **Profs**.

## Format Excel : grille vide

| Heures   | Lundi | Mardi | Mercredi | … |
|----------|-------|-------|----------|---|
| 8h - 9h  |       |       |          |   |
| 9h - 10h |       | X     |          |   |

* Première ligne : jours. Première colonne : créneaux avec heure de début et de fin (`8h - 9h`, `8h30 - 10h`, `08:00-09:00`), qui donnent la durée de chaque créneau.
* Une séance occupe des créneaux contigus d'un même jour dont la durée totale vaut la durée de la séance. Les heures au quart d'heure (`8h15 - 9h10`) sont acceptées. Pour des séances de 1h15 ou 1h45, passez la grille à 15 min.
* Une case vide est ouverte. Une case marquée `X` ou `fermé`, ou une cellule fusionnée vide, est fermée. Dans l'appli, un clic ouvre ou ferme une case (un bloc fusionné rouvert est redécoupé en créneaux).
* Le modèle téléchargeable va de 8h à 18h au pas de 30 min ou de 15 min, midi fermé ; la colonne Samedi est ajoutée si « Cours le samedi » est activé dans Configuration.

## Modèle de l'année

L'année est découpée en 4 segments : Sept–Nov (T1/S1/P1), Déc–Janv (T2/S1/P2), Févr–Mars (T2/S2/P3), Avr–Juin (T3/S2/P4). Des classes au trimestre, au semestre et en 4 périodes peuvent donc partager un lieu sans conflit. Par défaut, les segments d'hiver sont Déc–Janv et Févr–Mars : un lieu extérieur y est évité autant que possible.

## Règles du solveur

| Règle | Type |
|---|---|
| Séances placées sur des créneaux ouverts contigus de la bonne durée, même créneau toute l'année | stricte |
| Séances d'un niveau dans une même semaine : sans chevauchement, sur des jours différents | réglable |
| Un sport par période et par niveau (par classe avec les emplois du temps des profs), ou un par séance si le niveau le demande ; chaque sport au plus une fois | interdit de refaire un sport dans l'année ; hors « activité par séance » (6e), le même sport à tous les cours de la période ; les horaires ne bougent jamais : si un cours n'a aucun lieu libre, lui seul fait le sport de remplacement choisi (Sports → « S'il n'y a plus de place », par exemple badminton → tennis de table), sinon un autre sport de son niveau (marqué « * », le moins de séances possible, un cours sur vingt au plus) ; au-delà, l'appli dit quel changement suffit (une classe de plus dans un lieu, un sport de plus pour un niveau), après l'avoir vraiment essayé (réglable) |
| Sport prioritaire toujours placé, le plus tôt possible dans l'année (avec les horaires des profs, avant même d'éviter l'hiver) ; avec les horaires des profs, une classe dont le cours ne le permet pas est signalée ; une barrette impossible (une seule classe, ou lieu trop petit) est signalée et laissée de côté | stricte (réglable) |
| Lieu compatible avec le sport, disponible sur toute la période | stricte |
| Nombre de classes en même temps dans un lieu, selon l'heure et le sport, pour chaque segment et chaque semaine réelle du cycle commun. Une classe prend une part du lieu : la moitié si son sport y tient à 2, tout s'il y est seul. Des classes réunies avec le même prof comptent pour une | stricte |
| Barrette : au moins 2 classes (du niveau, ou de tout niveau si *tous niveaux*) ensemble, au même moment et dans le même lieu ; avec les horaires des profs, une classe sans partenaire à toutes ses heures est réunie dès que ça tombe bien, et un prof peut refuser la barrette pour un sport (sa classe y va alors seule) ; le planning écrit « avec 4D », et signale les classes pour qui aucune barrette n'est possible | stricte |
| Un professeur n'a jamais deux séances en même temps et ne va que dans ses lieux, s'il en a | stricte |
| Le prof choisi pour un sport ou un lieu un jour donné l'encadre ce jour-là (ce choix passe avant les lieux attribués) | stricte |
| Pas de lieu extérieur en hiver | réglable : souple (évité autant que possible, chaque écart est signalé), stricte ou ignorée |

## Structure

```
backend/   FastAPI, solveurs CP-SAT (app/solver.py : place les séances ; app/fixed.py : horaires des profs ; app/units.py : classes d'un niveau ; app/capacity.py : classes à la fois dans un lieu), import des profs (app/teachers_io.py), import/export Excel, tests pytest
frontend/  React + TypeScript + Tailwind + Zustand, tests vitest
```

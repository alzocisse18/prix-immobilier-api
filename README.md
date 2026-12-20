# API des prix immobiliers — Paris & Hauts-de-Seine

[![Tests](https://github.com/alzocisse18/prix-immobilier-api/actions/workflows/ci.yml/badge.svg)](https://github.com/alzocisse18/prix-immobilier-api/actions/workflows/ci.yml)

API REST qui répond à des questions concrètes sur les prix de l'immobilier, à partir de **toutes les ventes réelles**
enregistrées par l'administration fiscale (DVF, data.gouv.fr) : *combien coûte le m² à Courbevoie ?*
*comment a-t-il évolué depuis 2021 ?* *à quel prix se sont vendus les appartements à 500 m d'ici ?*

| | |
|---|---|
| **Données** | 766 000 lignes brutes → 236 000 ventes de logements exploitables (2021 → 2025), 20 arrondissements + 36 communes |
| **Stack** | Python · FastAPI · PostgreSQL · SQL · pytest · Docker · GitHub Actions |
| **Qualité** | 9 contrôles de qualité bloquants à chaque chargement + 22 tests pytest (dont l'API de bout en bout sur une vraie base PostgreSQL) en CI |
| **Performance** | Chargement et transformation en ~15 s (`COPY`), réponses en quelques millisecondes (index) |

## Exemples

```bash
curl "localhost:8000/estimation?code_commune=92026&surface=45"
```
```json
{"nom_commune": "Courbevoie", "type_local": "Appartement", "surface": 45.0,
 "periode": "2024-12-31 → 2025-12-31", "nb_ventes_reference": 953, "prix_m2_median": 6648,
 "estimation": 299000, "fourchette_basse": 263000, "fourchette_haute": 340000}
```

| Route | Rôle |
|---|---|
| `GET /communes?departement=92` | Communes et arrondissements disponibles |
| `GET /communes/{code}/prix?type_local=Appartement` | Prix médian au m² par année, quartiles, évolution |
| `GET /classement?annee=2025&ordre=desc` | Communes les plus (ou moins) chères |
| `GET /ventes/proches?latitude=…&longitude=…&rayon_m=500` | Ventes autour d'un point et leur prix médian |
| `GET /estimation?code_commune=…&surface=…` | Ordre de grandeur du prix d'un bien, avec fourchette |
| `GET /sante` | État de l'API et fraîcheur des données |

Documentation interactive générée automatiquement (OpenAPI) : **http://localhost:8000/docs**.
Les paramètres sont validés : une commune inconnue renvoie `404`, une surface négative `422`.

### Ce que disent les données (appartements, prix médian au m²)

| | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|
| Paris | 10 884 € | 10 755 € | 10 198 € | 9 616 € | 9 737 € |
| Hauts-de-Seine | 7 083 € | 7 152 € | 6 818 € | 6 389 € | 6 435 € |

Baisse d'environ 10 % entre 2022 et 2024 (hausse des taux d'intérêt), stabilisation en 2025.
Autour de La Défense : Puteaux −8 % et Courbevoie −12 % sur la période.

## Architecture

```
 data.gouv.fr (DVF)        Ingestion (Python)          PostgreSQL                                   API (FastAPI)
 ──────────────────        ──────────────────          ──────────                                   ─────────────
 10 fichiers CSV      ──►  téléchargement vérifié ──►  raw.dvf ──► staging.mutations ──► mart.ventes ──►  /communes, /classement,
 (75 et 92, 2021-2025)     et atomique, puis COPY      (brut,      (1 ligne par vente)   mart.prix_     /ventes/proches,
                                                       tout texte)                       communes        /estimation
                                                       └──── SQL + 9 contrôles, en une transaction ────┘
```

## Les pièges des données et comment ils sont traités

Le détail (et les alternatives écartées) est dans [docs/choix_techniques.md](docs/choix_techniques.md). En bref :

1. **Le prix est répété sur chaque ligne d'une vente.** Un appartement vendu avec une cave et un parking = 3 lignes
   portant chacune le prix total. Les données sont regroupées par vente avant tout calcul.
2. **Ventes groupées.** Quand plusieurs logements ou un local commercial sont vendus ensemble, le prix ne peut pas être
   rapporté à une surface : ces ventes sont écartées (chiffré : 243 000 ventes d'un seul logement sur 323 000).
3. **Valeurs aberrantes.** Ventes à l'euro symbolique, erreurs de surface : bornes larges (1 500 à 35 000 €/m², 9 à
   1 000 m²), 6 900 ventes écartées. Statistiques en **médiane**, robuste à ce qui reste.
4. **Erreurs de géocodage.** Des ventes d'Issy-les-Moulineaux placées à 83° de latitude (au pôle Nord) : la vente est
   gardée pour les statistiques, mais ses coordonnées sont effacées (759 ventes).
5. **Ventes à cheval sur deux arrondissements** (appartement dans le 7e, parking dans le 15e) : la vente est rattachée
   à la commune du logement. *Ce bug-là venait de ma première version, et c'est un contrôle de qualité qui l'a révélé.*

Si un contrôle échoue, **toute la transformation est annulée** (une seule transaction SQL) : l'API continue de
servir les données précédentes plutôt que des données fausses.

## Lancer le projet

Avec Docker :

```bash
docker compose up -d                                  # PostgreSQL + API
docker compose run --rm api python -m immo.pipeline   # télécharge et charge les données (~1 min)
# → http://localhost:8000/docs
```

Sans Docker (PostgreSQL installé localement) :

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e .
export DATABASE_URL=postgresql://utilisateur:motdepasse@localhost:5432/immo
python -m immo.pipeline            # ingestion + transformation + contrôles
uvicorn immo.api:app --reload      # API sur http://localhost:8000

TEST_DATABASE_URL=postgresql://…/immo_test pytest   # tests (la base de test est réinitialisée)
```

## Structure

```
src/immo/
  ingestion.py        téléchargement vérifié et chargement brut (COPY)
  transformation.py   exécute les fichiers SQL dans une transaction
  qualite.py          contrôles de qualité bloquants + rapport des exclusions
  api.py              routes FastAPI, schémas de réponse, pool de connexions
sql/                  raw → staging → mart
tests/                ingestion (sans réseau), règles de nettoyage, API de bout en bout
```

## Pistes d'amélioration

- Mise à jour automatique à chaque publication semestrielle de DVF (GitHub Actions planifié).
- Recherche géographique avec PostGIS (index spatial) si le périmètre s'étend à toute la France.
- Estimation plus fine : modèle tenant compte du nombre de pièces, de l'étage, de la proximité des transports.
- Inclure le neuf (VEFA), aujourd'hui exclu car ses prix ne sont pas comparables à l'ancien.
- Cache des réponses (les données ne changent que deux fois par an).

## Contact

**Alassane Cisse** — Étudiant en Master 1 Data à [Aivancity](https://www.aivancity.ai/) (Paris),
en recherche de **stage ou d'alternance en data engineering / data science**.

- Rythme en alternance : 1 semaine en cours, 3 semaines en entreprise
- Disponibilité : immédiate
- Autre projet : [Prévision de la consommation électrique française](https://github.com/alzocisse18/prevision-conso-electrique) (pipeline dbt, modèle comparé à RTE)
- ✉️ [alzocisse18@gmail.com](mailto:alzocisse18@gmail.com)
- 💼 [linkedin.com/in/alassane-cissé](https://www.linkedin.com/in/alassane-ciss%C3%A9)

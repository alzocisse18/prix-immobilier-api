"""Base de test : un petit jeu DVF fabriqué à la main, avec un cas par piège connu."""

import csv
import gzip
import os

import psycopg
import pytest

from immo import config, ingestion, transformation

URL_TEST = os.environ.get("TEST_DATABASE_URL")


def ligne(id_mutation, type_local, valeur, surface=None, commune="92026", nom="Courbevoie",
          date="2025-06-15", nature="Vente", lon="2.25", lat="48.897", pieces="2"):
    l = dict.fromkeys(ingestion.COLONNES, "")
    l.update(id_mutation=id_mutation, date_mutation=date, nature_mutation=nature,
             valeur_fonciere=str(valeur), code_commune=commune, nom_commune=nom,
             code_departement=commune[:2], type_local=type_local,
             surface_reelle_bati="" if surface is None else str(surface),
             nombre_pieces_principales=pieces if type_local in ("Appartement", "Maison") else "",
             longitude=lon, latitude=lat)
    return l


def jeu_de_test():
    lignes = [
        # Appartement + cave : 1 vente retenue, 300 000 € / 50 m² = 6 000 €/m²
        ligne("M1", "Appartement", 300000, 50), ligne("M1", "Dépendance", 300000),
        # Deux appartements vendus ensemble : prix non attribuable → exclu
        ligne("M2", "Appartement", 600000, 40), ligne("M2", "Appartement", 600000, 45),
        # Appartement + local commercial → exclu
        ligne("M3", "Appartement", 900000, 60), ligne("M3", "Local industriel. commercial ou assimilé", 900000, 80),
        # Vente en l'état futur d'achèvement (neuf) → exclue
        ligne("M4", "Appartement", 400000, 50, nature="Vente en l'état futur d'achèvement"),
        # Prix aberrant (1 € symbolique) → exclu
        ligne("M5", "Appartement", 1, 50),
        # Géocodage faux (latitude au pôle Nord) → vente gardée, coordonnées effacées
        ligne("M6", "Maison", 700000, 100, lat="83.5"),
        # Appartement dans le 7e, parking dans le 15e : la vente doit rester dans le 7e
        ligne("M7", "Appartement", 1400000, 100, commune="75107", nom="Paris 7e Arrondissement",
              lon="2.31", lat="48.856"),
        ligne("M7", "Dépendance", 1400000, commune="75115", nom="Paris 15e Arrondissement"),
    ]
    # 12 ventes simples à Courbevoie, de 5 000 à 7 200 €/m², pour les statistiques
    for i in range(12):
        lignes.append(ligne(f"C{i}", "Appartement", 40 * (5000 + 200 * i), 40, date=f"2025-{i + 1:02d}-10"))
    lignes.append(ligne("A2024", "Appartement", 200000, 40, date="2024-03-01"))  # 5 000 €/m² en 2024
    return lignes


@pytest.fixture(scope="session")
def base(tmp_path_factory):
    if not URL_TEST:
        pytest.skip("TEST_DATABASE_URL non défini (base PostgreSQL de test)")
    chemin = tmp_path_factory.mktemp("dvf") / "dvf_test.csv.gz"
    with gzip.open(chemin, "wt", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ingestion.COLONNES)
        w.writeheader()
        w.writerows(jeu_de_test())
    ingestion.charger([chemin], url=URL_TEST)
    transformation.transformer(url=URL_TEST)
    return URL_TEST


@pytest.fixture
def sql(base):
    with psycopg.connect(base) as conn:
        yield lambda q, *p: conn.execute(q, p).fetchall()


@pytest.fixture
def client(base, monkeypatch):
    from fastapi.testclient import TestClient
    from immo.api import app
    monkeypatch.setattr(config, "DATABASE_URL", base)
    with TestClient(app) as c:
        yield c

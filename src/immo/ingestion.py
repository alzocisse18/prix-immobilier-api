"""Ingestion des Demandes de valeurs foncières (DVF géolocalisées, data.gouv.fr).

1. Téléchargement de chaque fichier (un par département et par année), vérifié et atomique.
2. Chargement *tel quel* dans PostgreSQL (schéma raw), avec COPY, en une seule transaction.
"""

import csv
import gzip
import logging
import time
from pathlib import Path

import psycopg
import requests

from immo import config

log = logging.getLogger(__name__)

URL = "https://files.data.gouv.fr/geo-dvf/latest/csv/{annee}/departements/{dep}.csv.gz"

COLONNES = [
    "id_mutation", "date_mutation", "numero_disposition", "nature_mutation", "valeur_fonciere",
    "adresse_numero", "adresse_suffixe", "adresse_nom_voie", "adresse_code_voie", "code_postal",
    "code_commune", "nom_commune", "code_departement", "ancien_code_commune", "ancien_nom_commune",
    "id_parcelle", "ancien_id_parcelle", "numero_volume", "lot1_numero", "lot1_surface_carrez",
    "lot2_numero", "lot2_surface_carrez", "lot3_numero", "lot3_surface_carrez", "lot4_numero",
    "lot4_surface_carrez", "lot5_numero", "lot5_surface_carrez", "nombre_lots", "code_type_local",
    "type_local", "surface_reelle_bati", "nombre_pieces_principales", "code_nature_culture",
    "nature_culture", "code_nature_culture_speciale", "nature_culture_speciale", "surface_terrain",
    "longitude", "latitude",
]


def telecharger(annee: int, dep: str, dossier: Path = config.DOSSIER_DONNEES, essais: int = 3) -> Path:
    """Télécharge un fichier DVF. Écrit dans un .part puis renomme : jamais de fichier à moitié écrit."""
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / f"dvf_{annee}_{dep}.csv.gz"
    if cible.exists():
        log.info("%s déjà présent", cible.name)
        return cible
    partiel = cible.with_suffix(".gz.part")
    for essai in range(1, essais + 1):
        try:
            with requests.get(URL.format(annee=annee, dep=dep), stream=True, timeout=60) as r:
                r.raise_for_status()
                with open(partiel, "wb") as f:
                    for bloc in r.iter_content(1 << 20):
                        f.write(bloc)
            verifier(partiel)
            partiel.rename(cible)
            log.info("%s téléchargé (%.1f Mo)", cible.name, cible.stat().st_size / 1e6)
            return cible
        except (requests.RequestException, ValueError, EOFError, OSError) as e:
            partiel.unlink(missing_ok=True)
            if essai == essais:
                raise
            log.warning("Essai %d échoué pour %s : %s", essai, cible.name, e)
            time.sleep(5 * essai)
    raise AssertionError("inatteignable")


def verifier(chemin: Path) -> int:
    """Vérifie l'en-tête et que le fichier se décompresse jusqu'au bout. Renvoie le nombre de lignes."""
    with gzip.open(chemin, "rt", encoding="utf-8", newline="") as f:
        lecteur = csv.reader(f)
        entete = next(lecteur, None)
        if entete != COLONNES:
            raise ValueError(f"{chemin.name} : colonnes inattendues {entete}")
        n = sum(1 for _ in lecteur)
    if n == 0:
        raise ValueError(f"{chemin.name} : aucune ligne")
    return n


def charger(fichiers: list[Path], url: str = config.DATABASE_URL) -> int:
    """Recharge complètement raw.dvf. Une seule transaction : en cas d'erreur, l'ancienne table reste."""
    colonnes_sql = ", ".join(f"{c} text" for c in COLONNES)
    with psycopg.connect(url) as conn:
        conn.execute("create schema if not exists raw")
        conn.execute("drop table if exists raw.dvf cascade")
        conn.execute(f"create table raw.dvf ({colonnes_sql}, fichier_source text)")
        for chemin in fichiers:
            with conn.cursor() as cur, cur.copy(
                f"copy raw.dvf ({', '.join(COLONNES)}) from stdin with (format csv, header true)"
            ) as copie, gzip.open(chemin, "rb") as f:
                while bloc := f.read(1 << 20):
                    copie.write(bloc)
            conn.execute(
                "update raw.dvf set fichier_source = %s where fichier_source is null", (chemin.name,)
            )
        n = conn.execute("select count(*) from raw.dvf").fetchone()[0]
    log.info("raw.dvf : %d lignes chargées depuis %d fichiers", n, len(fichiers))
    return n


def main() -> None:
    fichiers = [telecharger(a, d) for a in config.ANNEES for d in config.DEPARTEMENTS]
    charger(fichiers)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    main()

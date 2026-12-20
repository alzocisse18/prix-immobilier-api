"""API REST des prix immobiliers (FastAPI).

Lancer : uvicorn immo.api:app --reload   puis ouvrir http://localhost:8000/docs
"""

import math
from contextlib import asynccontextmanager
from enum import Enum
from typing import Iterator

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from immo import config

RAYON_TERRE_M = 6_371_000


class TypeLocal(str, Enum):
    appartement = "Appartement"
    maison = "Maison"


# ---------- Schémas de réponse (documentés automatiquement dans /docs) ----------

class Sante(BaseModel):
    statut: str
    nb_ventes: int
    derniere_vente: str | None


class Commune(BaseModel):
    code_commune: str
    nom_commune: str
    code_departement: str
    nb_ventes: int


class PrixAnnuel(BaseModel):
    annee: int
    nb_ventes: int
    prix_m2_median: int
    prix_m2_q1: int
    prix_m2_q3: int


class HistoriquePrix(BaseModel):
    code_commune: str
    nom_commune: str
    type_local: TypeLocal
    evolution_pct: float | None
    annees: list[PrixAnnuel]


class LigneClassement(BaseModel):
    rang: int
    code_commune: str
    nom_commune: str
    nb_ventes: int
    prix_m2_median: int


class Vente(BaseModel):
    date_mutation: str
    type_local: TypeLocal
    surface: float
    nb_pieces: int | None
    valeur_fonciere: float
    prix_m2: int
    distance_m: int


class VentesProches(BaseModel):
    nb_ventes: int
    prix_m2_median: int | None
    ventes: list[Vente]


class Estimation(BaseModel):
    code_commune: str
    nom_commune: str
    type_local: TypeLocal
    surface: float
    periode: str
    nb_ventes_reference: int
    prix_m2_median: int
    estimation: int
    fourchette_basse: int
    fourchette_haute: int


# ---------- Connexions : un pool partagé, ouvert au démarrage ----------

pool: ConnectionPool | None = None


@asynccontextmanager
async def cycle_de_vie(app: FastAPI):
    global pool
    pool = ConnectionPool(config.DATABASE_URL, min_size=1, max_size=10,
                          kwargs={"row_factory": dict_row}, open=True)
    yield
    pool.close()


def connexion() -> Iterator[psycopg.Connection]:
    """Dépendance FastAPI : prête une connexion du pool le temps d'une requête."""
    with pool.connection() as conn:
        yield conn


app = FastAPI(
    title="API des prix immobiliers — Paris & Hauts-de-Seine",
    description="Prix au m² issus des ventes réelles (DVF, data.gouv.fr), 2021-2025.",
    version="0.1.0",
    lifespan=cycle_de_vie,
)


def commune_ou_404(conn: psycopg.Connection, code: str) -> dict:
    ligne = conn.execute(
        "select code_commune, min(nom_commune) as nom_commune from mart.prix_communes "
        "where code_commune = %s group by code_commune", (code,)
    ).fetchone()
    if ligne is None:
        raise HTTPException(404, f"Commune {code} inconnue (codes INSEE du 75 et du 92, ex. 92062)")
    return ligne


# ---------- Routes ----------

@app.get("/sante", response_model=Sante, tags=["technique"])
def sante(conn=Depends(connexion)):
    """Vérifie que l'API répond et que la base contient des données."""
    ligne = conn.execute(
        "select count(*) as n, max(date_mutation)::text as derniere from mart.ventes"
    ).fetchone()
    return Sante(statut="ok", nb_ventes=ligne["n"], derniere_vente=ligne["derniere"])


@app.get("/communes", response_model=list[Commune], tags=["communes"])
def lister_communes(
    departement: str | None = Query(None, pattern="^(75|92)$", description="75 ou 92"),
    conn=Depends(connexion),
):
    """Communes (et arrondissements de Paris) disponibles, avec leur nombre de ventes."""
    return conn.execute(
        """
        select code_commune, min(nom_commune) as nom_commune,
               min(code_departement) as code_departement, count(*) as nb_ventes
        from mart.ventes
        where %(dep)s::text is null or code_departement = %(dep)s
        group by code_commune
        order by code_commune
        """,
        {"dep": departement},
    ).fetchall()


@app.get("/communes/{code_commune}/prix", response_model=HistoriquePrix, tags=["communes"])
def historique_prix(
    code_commune: str,
    type_local: TypeLocal = TypeLocal.appartement,
    conn=Depends(connexion),
):
    """Prix médian au m² par année, avec les quartiles (la moitié des ventes est entre Q1 et Q3)."""
    commune = commune_ou_404(conn, code_commune)
    annees = conn.execute(
        """
        select annee, nb_ventes, prix_m2_median, prix_m2_q1, prix_m2_q3
        from mart.prix_communes
        where code_commune = %s and type_local = %s
        order by annee
        """,
        (code_commune, type_local.value),
    ).fetchall()
    evolution = None
    if len(annees) >= 2:
        premier, dernier = annees[0]["prix_m2_median"], annees[-1]["prix_m2_median"]
        evolution = round(100 * (dernier - premier) / premier, 1)
    return HistoriquePrix(**commune, type_local=type_local, evolution_pct=evolution, annees=annees)


@app.get("/classement", response_model=list[LigneClassement], tags=["communes"])
def classement(
    annee: int = Query(2025, ge=2021, le=2025),
    type_local: TypeLocal = TypeLocal.appartement,
    ordre: str = Query("desc", pattern="^(asc|desc)$", description="desc : les plus chères d'abord"),
    min_ventes: int = Query(30, ge=1, description="Écarte les médianes calculées sur trop peu de ventes"),
    limite: int = Query(10, ge=1, le=100),
    conn=Depends(connexion),
):
    """Communes classées par prix médian au m²."""
    sens = "desc" if ordre == "desc" else "asc"  # valeur validée : pas d'injection possible
    return conn.execute(
        f"""
        select row_number() over (order by prix_m2_median {sens}) as rang,
               code_commune, nom_commune, nb_ventes, prix_m2_median
        from mart.prix_communes
        where annee = %s and type_local = %s and nb_ventes >= %s
        order by prix_m2_median {sens}
        limit %s
        """,
        (annee, type_local.value, min_ventes, limite),
    ).fetchall()


@app.get("/ventes/proches", response_model=VentesProches, tags=["ventes"])
def ventes_proches(
    latitude: float = Query(..., ge=48.7, le=49.0, examples=[48.8924]),
    longitude: float = Query(..., ge=2.1, le=2.5, examples=[2.2382]),
    rayon_m: int = Query(500, ge=50, le=3000),
    type_local: TypeLocal | None = None,
    depuis: int = Query(2024, ge=2021, le=2025, description="Année de début"),
    limite: int = Query(20, ge=1, le=200),
    conn=Depends(connexion),
):
    """Ventes autour d'un point, de la plus récente à la plus ancienne, et leur prix médian au m².

    Pré-filtre sur un carré (utilise l'index latitude/longitude), puis distance exacte (haversine).
    """
    params = {
        "lat": latitude, "lon": longitude, "rayon": rayon_m, "depuis": depuis,
        "type": type_local.value if type_local else None, "limite": limite,
        "dlat": rayon_m / 111_320,
        # un degré de longitude est plus court qu'un degré de latitude (×cos(latitude))
        "dlon": rayon_m / (111_320 * math.cos(math.radians(latitude))),
        "R": RAYON_TERRE_M,
    }
    filtre = """
        with candidates as (
            select *, round(2 * %(R)s * asin(sqrt(
                       power(sin(radians(latitude - %(lat)s) / 2), 2)
                     + cos(radians(%(lat)s)) * cos(radians(latitude))
                     * power(sin(radians(longitude - %(lon)s) / 2), 2)
                   )))::int as distance_m
            from mart.ventes
            where latitude between %(lat)s - %(dlat)s and %(lat)s + %(dlat)s
              and longitude between %(lon)s - %(dlon)s and %(lon)s + %(dlon)s
              and annee >= %(depuis)s
              and (%(type)s::text is null or type_local = %(type)s)
        )
        select * from candidates where distance_m <= %(rayon)s
    """
    stats = conn.execute(
        f"select count(*) as n, round(percentile_cont(0.5) within group (order by prix_m2))::int as med "
        f"from ({filtre}) v", params
    ).fetchone()
    ventes = conn.execute(
        f"select date_mutation::text, type_local, surface, nb_pieces, valeur_fonciere, prix_m2, distance_m "
        f"from ({filtre}) v order by date_mutation desc, distance_m limit %(limite)s", params
    ).fetchall()
    return VentesProches(nb_ventes=stats["n"], prix_m2_median=stats["med"], ventes=ventes)


@app.get("/estimation", response_model=Estimation, tags=["ventes"])
def estimation(
    code_commune: str,
    surface: float = Query(..., gt=8, le=1000),
    type_local: TypeLocal = TypeLocal.appartement,
    conn=Depends(connexion),
):
    """Estimation simple : surface × prix médian au m² des 12 derniers mois de données de la commune.

    La fourchette va du 1er au 3e quartile. Ce n'est pas une estimation fine (étage, état,
    rue... sont ignorés) : c'est un ordre de grandeur, et l'API le dit.
    """
    commune = commune_ou_404(conn, code_commune)
    ligne = conn.execute(
        """
        with fin as (select max(date_mutation) as d from mart.ventes)
        select count(*) as n,
               (select d from fin) - interval '12 months' as debut, (select d from fin) as fin,
               percentile_cont(0.5)  within group (order by prix_m2) as med,
               percentile_cont(0.25) within group (order by prix_m2) as q1,
               percentile_cont(0.75) within group (order by prix_m2) as q3
        from mart.ventes
        where code_commune = %s and type_local = %s
          and date_mutation > (select d from fin) - interval '12 months'
        """,
        (code_commune, type_local.value),
    ).fetchone()
    if ligne["n"] < 10:
        raise HTTPException(422, f"Trop peu de ventes récentes ({ligne['n']}) pour estimer : au moins 10")
    return Estimation(
        **commune, type_local=type_local, surface=surface,
        periode=f"{ligne['debut']:%Y-%m-%d} → {ligne['fin']:%Y-%m-%d}",
        nb_ventes_reference=ligne["n"],
        prix_m2_median=round(ligne["med"]),
        estimation=round(surface * ligne["med"], -3),
        fourchette_basse=round(surface * ligne["q1"], -3),
        fourchette_haute=round(surface * ligne["q3"], -3),
    )

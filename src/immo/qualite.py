"""Contrôles de qualité des données.

Chaque contrôle est une requête qui doit renvoyer 0 ligne (même principe que les tests dbt).
Un contrôle en échec lève une erreur : la transformation est annulée, l'API continue de
servir les données de la veille plutôt que des données fausses.
"""

import logging

import psycopg

log = logging.getLogger(__name__)

CONTROLES = {
    "valeur foncière unique par mutation": """
        select id_mutation from staging.mutations where nb_valeurs_distinctes > 1
    """,
    "une seule ligne par vente": """
        select id_mutation from mart.ventes group by id_mutation having count(*) > 1
    """,
    "prix au m² cohérent avec prix et surface": """
        select id_mutation from mart.ventes where abs(prix_m2 - valeur_fonciere / surface) > 1
    """,
    "coordonnées dans Paris / Hauts-de-Seine": """
        select id_mutation from mart.ventes
        where (longitude is null) <> (latitude is null)
           or longitude not between 2.1 and 2.5 or latitude not between 48.7 and 49.0
    """,
    "un seul nom par code commune": """
        select code_commune from mart.ventes group by code_commune having count(distinct nom_commune) > 1
    """,
    "aucune vente dans le futur": """
        select id_mutation from mart.ventes where date_mutation > current_date
    """,
    "type de logement connu": """
        select id_mutation from mart.ventes where type_local not in ('Appartement', 'Maison')
    """,
    "médiane comprise entre les quartiles": """
        select code_commune from mart.prix_communes
        where not (prix_m2_q1 <= prix_m2_median and prix_m2_median <= prix_m2_q3)
    """,
    "toutes les ventes sont agrégées": """
        select 1 where (select count(*) from mart.ventes)
                    <> (select coalesce(sum(nb_ventes), 0) from mart.prix_communes)
    """,
}


class ErreurQualite(Exception):
    pass


def controler(conn: psycopg.Connection) -> None:
    echecs = []
    for nom, requete in CONTROLES.items():
        n = len(conn.execute(requete).fetchall())
        log.info("%s %s", "OK   " if n == 0 else "ÉCHEC", nom + ("" if n == 0 else f" ({n} lignes)"))
        if n:
            echecs.append(f"{nom} : {n} lignes")
    if echecs:
        raise ErreurQualite("; ".join(echecs))
    rapport(conn)


def rapport(conn: psycopg.Connection) -> None:
    """Combien de ventes chaque règle écarte : un filtrage doit toujours être chiffré."""
    lignes = conn.execute("""
        select
            count(*)                                                           as mutations,
            count(*) filter (where nature_mutation = 'Vente')                  as ventes,
            count(*) filter (where nature_mutation = 'Vente' and nb_logements = 1
                             and nb_locaux_activite = 0)                       as un_logement,
            (select count(*) from mart.ventes)                                 as retenues
        from staging.mutations
    """).fetchone()
    log.info("Mutations : %d → ventes : %d → un seul logement : %d → retenues : %d", *lignes)

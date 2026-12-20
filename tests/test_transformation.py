"""Chaque règle de nettoyage, vérifiée sur le jeu de test (base PostgreSQL requise)."""

import psycopg
import pytest

from immo import qualite


def test_un_appartement_avec_cave_est_une_seule_vente(sql):
    assert sql("select surface, prix_m2 from mart.ventes where id_mutation = 'M1'") == [(50, 6000)]


@pytest.mark.parametrize("mutation", ["M2", "M3", "M4", "M5"])
def test_ventes_non_exploitables_exclues(sql, mutation):
    """Plusieurs logements, local commercial, neuf (VEFA), prix aberrant."""
    assert sql("select 1 from mart.ventes where id_mutation = %s", mutation) == []


def test_coordonnees_fausses_effacees_mais_vente_gardee(sql):
    assert sql("select latitude, longitude from mart.ventes where id_mutation = 'M6'") == [(None, None)]


def test_commune_du_logement_et_pas_de_la_dependance(sql):
    assert sql("select code_commune, nom_commune from mart.ventes where id_mutation = 'M7'") == [
        ("75107", "Paris 7e Arrondissement")
    ]


def test_mediane_par_commune(sql):
    # 12 ventes de 5 000 à 7 200 €/m² + M1 (6 000) → médiane 6 000 ; + maison M6 à part
    assert sql("""select nb_ventes, prix_m2_median from mart.prix_communes
                  where code_commune = '92026' and type_local = 'Appartement' and annee = 2025""") == [(13, 6000)]


def test_un_controle_en_echec_bloque_et_annule(base):
    with psycopg.connect(base) as conn:
        conn.execute("update mart.ventes set prix_m2 = prix_m2 + 100 where id_mutation = 'M1'")
        with pytest.raises(qualite.ErreurQualite, match="prix au m²"):
            qualite.controler(conn)
        conn.rollback()
    with psycopg.connect(base) as conn:  # rien n'a été modifié
        assert conn.execute("select prix_m2 from mart.ventes where id_mutation = 'M1'").fetchone() == (6000,)

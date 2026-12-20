"""Tests de l'API de bout en bout : requête HTTP → SQL → réponse JSON (base PostgreSQL requise)."""


def test_sante(client):
    r = client.get("/sante")
    assert r.status_code == 200
    assert r.json()["statut"] == "ok"


def test_communes_filtrees_par_departement(client):
    codes = [c["code_commune"] for c in client.get("/communes", params={"departement": "75"}).json()]
    assert codes == ["75107"]
    assert client.get("/communes", params={"departement": "13"}).status_code == 422


def test_historique_et_evolution(client):
    r = client.get("/communes/92026/prix").json()
    assert [a["annee"] for a in r["annees"]] == [2024, 2025]
    assert r["evolution_pct"] == 20.0  # 5 000 → 6 000 €/m²


def test_commune_inconnue(client):
    assert client.get("/communes/99999/prix").status_code == 404


def test_classement(client):
    r = client.get("/classement", params={"min_ventes": 1}).json()
    assert [l["code_commune"] for l in r] == ["75107", "92026"]
    assert client.get("/classement", params={"ordre": "n'importe quoi"}).status_code == 422


def test_ventes_proches(client):
    r = client.get("/ventes/proches", params={"latitude": 48.897, "longitude": 2.25, "rayon_m": 100,
                                              "depuis": 2021, "limite": 3}).json()
    assert r["nb_ventes"] == 14  # Courbevoie : 13 appartements en 2025 + 1 en 2024 ; M6 n'a plus de coordonnées
    assert len(r["ventes"]) == 3
    assert r["ventes"][0]["date_mutation"] >= r["ventes"][1]["date_mutation"]


def test_estimation(client):
    r = client.get("/estimation", params={"code_commune": "92026", "surface": 50}).json()
    assert r["prix_m2_median"] == 6000
    assert r["estimation"] == 300000
    assert r["fourchette_basse"] < r["estimation"] < r["fourchette_haute"]


def test_estimation_refusee_sans_donnees_suffisantes(client):
    assert client.get("/estimation", params={"code_commune": "75107", "surface": 50}).status_code == 422
    assert client.get("/estimation", params={"code_commune": "92026", "surface": -5}).status_code == 422

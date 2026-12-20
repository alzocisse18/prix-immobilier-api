"""Tests de l'ingestion, sans réseau ni base de données."""

import gzip

import pytest
import requests

from immo import ingestion


def ecrire_gz(chemin, texte):
    with gzip.open(chemin, "wt", encoding="utf-8") as f:
        f.write(texte)


def test_verifier_accepte_un_fichier_valide(tmp_path):
    f = tmp_path / "ok.csv.gz"
    ecrire_gz(f, ",".join(ingestion.COLONNES) + "\n" + "," * (len(ingestion.COLONNES) - 1) + "\n")
    assert ingestion.verifier(f) == 1


def test_verifier_refuse_des_colonnes_inattendues(tmp_path):
    f = tmp_path / "ko.csv.gz"
    ecrire_gz(f, "a,b,c\n1,2,3\n")
    with pytest.raises(ValueError, match="colonnes inattendues"):
        ingestion.verifier(f)


def test_verifier_refuse_un_fichier_vide(tmp_path):
    f = tmp_path / "vide.csv.gz"
    ecrire_gz(f, ",".join(ingestion.COLONNES) + "\n")
    with pytest.raises(ValueError, match="aucune ligne"):
        ingestion.verifier(f)


def test_verifier_refuse_un_fichier_tronque(tmp_path):
    f = tmp_path / "tronque.csv.gz"
    ecrire_gz(f, ",".join(ingestion.COLONNES) + "\n" + "x," * 39 + "x\n" * 5000)
    f.write_bytes(f.read_bytes()[:-200])  # téléchargement coupé
    with pytest.raises((EOFError, OSError)):
        ingestion.verifier(f)


def test_un_telechargement_rate_ne_laisse_aucun_fichier(tmp_path, monkeypatch):
    def panne(*args, **kwargs):
        raise requests.ConnectionError("serveur injoignable")

    monkeypatch.setattr(ingestion.requests, "get", panne)
    monkeypatch.setattr(ingestion.time, "sleep", lambda s: None)
    with pytest.raises(requests.ConnectionError):
        ingestion.telecharger(2025, "92", dossier=tmp_path)
    assert list(tmp_path.iterdir()) == []

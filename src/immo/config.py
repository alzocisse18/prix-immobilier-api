"""Configuration lue dans les variables d'environnement (principe des 12 facteurs)."""

import os
from pathlib import Path

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://immo:immo@localhost:5432/immo")

DOSSIER_DONNEES = Path(os.environ.get("DOSSIER_DONNEES", "data/raw"))

# Paris et Hauts-de-Seine, cinq années complètes de DVF
DEPARTEMENTS = os.environ.get("DEPARTEMENTS", "75,92").split(",")
ANNEES = [int(a) for a in os.environ.get("ANNEES", "2021,2022,2023,2024,2025").split(",")]

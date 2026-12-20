"""Exécute les transformations SQL (raw → staging → mart), puis les contrôles de qualité."""

import logging
from pathlib import Path

import psycopg

from immo import config
from immo.qualite import controler

log = logging.getLogger(__name__)

DOSSIER_SQL = Path(__file__).resolve().parents[2] / "sql"


def transformer(url: str = config.DATABASE_URL) -> None:
    """Rejoue tous les fichiers SQL dans l'ordre, en une transaction : tout passe ou rien ne change."""
    with psycopg.connect(url) as conn:
        for fichier in sorted(DOSSIER_SQL.glob("*.sql")):
            log.info("Exécution de %s", fichier.name)
            conn.execute(fichier.read_text(encoding="utf-8"))
        # Les contrôles tournent DANS la transaction : s'ils échouent, les tables précédentes restent.
        controler(conn)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    transformer()

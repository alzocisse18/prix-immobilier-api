"""Pipeline complet : ingestion puis transformation et contrôles."""

import logging

from immo import ingestion, transformation

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ingestion.main()
    transformation.transformer()

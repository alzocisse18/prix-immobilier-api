# Choix techniques

| Choix | Pourquoi | Alternative écartée |
|---|---|---|
| **PostgreSQL** | Une API sert beaucoup de petites requêtes concurrentes : il faut un vrai serveur de base de données, avec des connexions simultanées, des index et des transactions. | DuckDB (utilisé dans mon autre projet) : excellent pour l'analyse dans un fichier, pas fait pour servir une API à plusieurs utilisateurs. |
| **FastAPI** | Validation des paramètres et documentation OpenAPI générées à partir des types Python ; réponses typées avec Pydantic. | Flask : plus de code à écrire pour la validation et la documentation. |
| **SQL écrit à la main (psycopg), pas d'ORM** | Les requêtes sont analytiques (médianes, fenêtres) : le SQL est plus lisible et plus maîtrisé qu'à travers un ORM. Paramètres toujours passés séparément (`%s`) : pas d'injection SQL. | SQLAlchemy ORM : utile pour une application avec beaucoup d'écritures et de relations, superflu ici. |
| **Pool de connexions** | Ouvrir une connexion PostgreSQL coûte cher ; le pool en garde quelques-unes ouvertes et les prête à chaque requête. | Une connexion par requête : lent sous charge. |
| **`COPY` pour le chargement** | 766 000 lignes en quelques secondes, en flux depuis le fichier compressé. | `INSERT` ligne par ligne : des centaines de fois plus lent. |
| **Brut tout en texte** | La couche raw est une copie fidèle de la source : aucune ligne rejetée au chargement. Les conversions de type se font en SQL, où on peut les contrôler. | Typer dès le chargement : une seule valeur mal formée fait échouer tout le fichier. |
| **Transformation et contrôles dans une seule transaction** | Si un contrôle échoue, rien n'est remplacé : l'API sert les données précédentes, jamais des données à moitié construites. | Contrôler après coup : des données fausses seraient servies entre-temps. |
| **Médiane plutôt que moyenne** | Une seule vente atypique (hôtel particulier, erreur de saisie) déplace la moyenne, pas la médiane. Quartiles fournis pour montrer la dispersion. | Moyenne. |
| **Recherche géographique : carré puis distance exacte** | Le filtre sur un carré utilise l'index (latitude, longitude) et élimine presque tout ; la distance exacte (haversine) n'est calculée que sur les candidats. | PostGIS : la bonne solution à l'échelle de la France, une dépendance de trop pour 2 départements. |
| **Tests contre un vrai PostgreSQL** | Les règles de nettoyage sont en SQL : il faut les tester sur le vrai moteur. Le jeu de test contient un cas par piège identifié. En CI, PostgreSQL tourne comme service GitHub Actions. | SQLite en mémoire : SQL différent (pas de `percentile_cont`), les tests ne prouveraient rien. |
| **Configuration par variables d'environnement** | Le même code tourne en local, en Docker et en CI ; aucun mot de passe dans le code. | Fichier de configuration versionné. |

## Problèmes de qualité rencontrés

1. **Prix répété par ligne** : `valeur_fonciere` est le prix de la mutation entière, répété sur chaque lot. Un contrôle
   vérifie qu'il est bien identique sur toutes les lignes d'une mutation.
2. **Ventes groupées** : 346 463 mutations → 322 763 ventes classiques → 243 001 d'un seul logement sans local
   d'activité → 236 123 après bornes de plausibilité. Chaque étape est chiffrée dans le journal à chaque chargement.
3. **Géocodage faux** : des coordonnées au pôle Nord ou au large de l'Afrique. Repérées par le contrôle
   « coordonnées dans Paris / Hauts-de-Seine » lors du premier chargement, effacées depuis (759 ventes).
4. **Ventes sur deux arrondissements** : ma première version prenait `min(code_commune)` et `min(nom_commune)`
   séparément, ce qui associait le code du 7e au nom du 15e. Corrigé en prenant la commune de la ligne du logement,
   et protégé par un contrôle « un seul nom par code commune » et un test.
5. **Encodage** : la base doit être en UTF-8 (« Dépendance ») ; une base créée en `SQL_ASCII` stocke les accents
   de travers sans erreur. L'image Docker officielle de PostgreSQL est en UTF-8 par défaut.

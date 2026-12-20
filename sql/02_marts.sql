-- Marts : les tables lues par l'API.
drop schema if exists mart cascade;
create schema mart;

-- Ventes de logements exploitables pour calculer un prix au m².
-- Règles (chaque exclusion est comptée dans le rapport de qualité) :
--   * vente classique de l'ancien (pas de VEFA, d'échange, d'adjudication...)
--   * exactement un logement, sans local d'activité : sinon le prix couvre plusieurs biens
--     et ne peut pas être rapporté à une seule surface (les caves/parkings sont tolérés)
--   * surface et prix plausibles (bornes larges, pour écarter les erreurs de saisie,
--     les ventes à l'euro symbolique ou entre membres d'une famille)
create table mart.ventes as
select
    id_mutation,
    date_mutation,
    extract(year from date_mutation)::int             as annee,
    code_commune,
    nom_commune,
    code_departement,
    type_local,
    surface,
    nb_pieces,
    nb_dependances,
    valeur_fonciere,
    round(valeur_fonciere / surface)::int              as prix_m2,
    longitude,
    latitude
from staging.mutations
where nature_mutation = 'Vente'
  and nb_logements = 1
  and nb_locaux_activite = 0
  and surface between 9 and 1000
  and valeur_fonciere >= 15000
  and valeur_fonciere / surface between 1500 and 35000;

alter table mart.ventes add primary key (id_mutation);
create index on mart.ventes (code_commune, type_local, date_mutation);
create index on mart.ventes (latitude, longitude);

-- Prix au m² par commune (ou arrondissement), type de logement et année.
-- Médiane plutôt que moyenne : robuste aux ventes atypiques qui restent après filtrage.
create table mart.prix_communes as
select
    code_commune,
    min(nom_commune)                                                       as nom_commune,
    type_local,
    annee,
    count(*)                                                               as nb_ventes,
    round(percentile_cont(0.5)  within group (order by prix_m2))::int      as prix_m2_median,
    round(percentile_cont(0.25) within group (order by prix_m2))::int      as prix_m2_q1,
    round(percentile_cont(0.75) within group (order by prix_m2))::int      as prix_m2_q3
from mart.ventes
group by code_commune, type_local, annee;

alter table mart.prix_communes add primary key (code_commune, type_local, annee);

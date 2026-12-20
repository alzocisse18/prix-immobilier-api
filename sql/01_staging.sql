-- Staging : une ligne par mutation (vente), avec ses caractéristiques agrégées.
-- Piège DVF : la valeur foncière est celle de la mutation entière, répétée sur chaque ligne
-- (un appartement vendu avec une cave et un parking = 3 lignes, 3 fois le même prix).
-- Il ne faut donc jamais la sommer ni la diviser par la surface d'une seule ligne sans précaution.
drop schema if exists staging cascade;
create schema staging;

create table staging.mutations as
select
    id_mutation,
    min(date_mutation)::date                                              as date_mutation,
    min(nature_mutation)                                                  as nature_mutation,
    -- Commune du logement, pas min(code) et min(nom) calculés séparément : une vente peut
    -- porter sur des lots de deux arrondissements (appartement dans le 7e, parking dans le 15e),
    -- et deux min() indépendants associeraient le code de l'un au nom de l'autre.
    -- Les mutations retenues n'ont qu'un logement : ces trois valeurs viennent de la même ligne.
    max(code_commune) filter (where type_local in ('Appartement', 'Maison'))     as code_commune,
    max(nom_commune) filter (where type_local in ('Appartement', 'Maison'))      as nom_commune,
    max(code_departement) filter (where type_local in ('Appartement', 'Maison')) as code_departement,
    -- la valeur est identique sur toutes les lignes d'une mutation (vérifié par un contrôle)
    max(valeur_fonciere::numeric)                                         as valeur_fonciere,
    count(distinct valeur_fonciere)                                       as nb_valeurs_distinctes,
    count(*) filter (where type_local in ('Appartement', 'Maison'))       as nb_logements,
    count(*) filter (where type_local = 'Dépendance')                     as nb_dependances,
    count(*) filter (where type_local like 'Local industriel%')           as nb_locaux_activite,
    max(type_local) filter (where type_local in ('Appartement', 'Maison')) as type_local,
    max(surface_reelle_bati::numeric)
        filter (where type_local in ('Appartement', 'Maison'))            as surface,
    max(nombre_pieces_principales::int)
        filter (where type_local in ('Appartement', 'Maison'))            as nb_pieces,
    max(longitude::double precision)
        filter (where type_local in ('Appartement', 'Maison'))            as longitude,
    max(latitude::double precision)
        filter (where type_local in ('Appartement', 'Maison'))            as latitude
from raw.dvf
group by id_mutation;

-- Erreurs de géocodage dans la source (ex. Issy-les-Moulineaux placée à 83° de latitude,
-- au pôle Nord) : on garde la vente pour les statistiques par commune, mais on efface ses
-- coordonnées, pour qu'elle n'apparaisse jamais dans une recherche géographique.
update staging.mutations
set longitude = null, latitude = null
where not (longitude between 2.1 and 2.5 and latitude between 48.7 and 49.0);
